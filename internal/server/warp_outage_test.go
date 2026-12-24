package server_test

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/warp"
)

func writeWarpState(t *testing.T, home, body string) {
	t.Helper()
	d := filepath.Join(home, ".config", "macminiops")
	if err := os.MkdirAll(d, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(d, "warp-sysproxy.json"), []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
}

// Proxy sistem yang dimatikan penjaga dan belum menyala lagi harus muncul sebagai peringatan di /api/alerts;
// begitu menyala lagi (on_at terisi) atau catatannya rusak, peringatan itu tidak ada.
func TestAlertsWarnWhileSystemProxyIsOffByGuard(t *testing.T) {
	cases := []struct {
		name, body string
		want       bool
	}{
		{"mati", `{"services":{},"last_off":{"off_at":%d}}`, true},
		{"sudah menyala lagi", `{"services":{},"last_off":{"off_at":%d,"on_at":%d}}`, false},
		{"tanpa catatan", `{"services":{}}`, false},
		{"rusak", `{"services":{},"last_off":{"off_at":"x"}}`, false},
		{"bukan json", `tidak`, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			o := testenv.NewOpsEnv(t, "")
			off := o.App.Now().Add(-2 * time.Hour).Unix()
			body := c.body
			if n := strings.Count(body, "%d"); n == 1 {
				body = fmt.Sprintf(body, off)
			} else if n == 2 {
				body = fmt.Sprintf(body, off, off+600)
			}
			writeWarpState(t, o.Home, body)
			code, out := o.GetJSON("/api/alerts")
			if code != 200 {
				t.Fatalf("alerts: %d %s", code, out)
			}
			got := strings.Contains(out, `"warp-sysproxy-off"`) && strings.Contains(out, `"code":"warp.autooff"`) && strings.Contains(out, `"#/sistem/proxy"`)
			if got != c.want {
				t.Fatalf("peringatan=%v, seharusnya %v: %s", got, c.want, out)
			}
		})
	}
}

func TestOutageInTheFutureIsIgnored(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	writeWarpState(t, o.Home, fmt.Sprintf(`{"services":{},"last_off":{"off_at":%d}}`, o.App.Now().Add(time.Hour).Unix()))
	if warp.OutageNow(o.App) != nil {
		t.Fatal("waktu mati di masa depan harus diabaikan")
	}
}

// Mode ketat yang sedang menahan lalu lintas juga peringatan di semua halaman, dengan kalimat yang berbeda dari "dimatikan penjaga".
func TestAlertsWarnWhileStrictModeHoldsTraffic(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	writeWarpState(t, o.Home, fmt.Sprintf(`{"services":{},"strict":true,"held":{"at":%d}}`, o.App.Now().Add(-time.Hour).Unix()))
	if _, out := o.GetJSON("/api/alerts"); !strings.Contains(out, `"code":"warp.held"`) || strings.Contains(out, `"warp.autooff"`) {
		t.Fatal(out)
	}
	writeWarpState(t, o.Home, `{"services":{},"strict":true}`)
	if warp.OutageNow(o.App) != nil {
		t.Fatal("mode ketat tanpa penahanan bukan gangguan")
	}
}

// Keadaan cakupan Semua aplikasi yang perlu diketahui muncul di semua halaman; keadaan biasa dan berkas rusak tidak.
func TestAlertsForAllAppsCoverage(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	old := warp.TunStatusFile
	t.Cleanup(func() { warp.TunStatusFile = old })
	warp.TunStatusFile = filepath.Join(t.TempDir(), "status.json")
	now := o.App.Now()
	for state, code := range map[string]string{"held": "tun.held", "waiting": "tun.waiting", "failed": "tun.failed", "on": "", "trial": "", "off": "", "<b>": ""} {
		if err := os.WriteFile(warp.TunStatusFile, []byte(fmt.Sprintf(`{"state":%q,"since":%d,"kept":true}`, state, now.Unix()-60)), 0o600); err != nil {
			t.Fatal(err)
		}
		got := warp.TunFindings(now)
		if (code == "") != (len(got) == 0) || (code != "" && got[0].Code != code) {
			t.Errorf("%s: %+v", state, got)
		}
	}
	// Percobaan yang gagal hanya tampil di tab Proxy, tidak menempel di lonceng.
	for _, bad := range []string{fmt.Sprintf(`{"state":"failed","since":%d}`, now.Unix()-60), "", "bukan json", `{"state":"held"}`, fmt.Sprintf(`{"state":"held","since":%d}`, now.Unix()+3600)} {
		if err := os.WriteFile(warp.TunStatusFile, []byte(bad), 0o600); err != nil {
			t.Fatal(err)
		}
		if got := warp.TunFindings(now); got != nil {
			t.Errorf("%q: %+v", bad, got)
		}
	}
}
