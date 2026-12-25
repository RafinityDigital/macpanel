package server_test

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/warp"
)

// Setting up again while it is on stops the VPN. If it does not come back on, that must be visible on every page: a browser on the same Mac is disconnected
// when the route changes, so the error response may never arrive.
func TestAlertsWhenSettingUpAgainLeftAllAppsOff(t *testing.T) {
	old := warp.TunStatusFile
	t.Cleanup(func() { warp.TunStatusFile = old })
	warp.TunStatusFile = filepath.Join(t.TempDir(), "status.json")
	for _, c := range []struct {
		name, note string
		ago        time.Duration
		want       bool
	}{
		{"gagal menyala lagi", `{"at":%d,"why":"no_internet"}`, time.Minute, true},
		{"masih berjalan", `{"at":%d,"pid":4242}`, time.Minute, false},
		{"terputus di tengah jalan", `{"at":%d,"pid":4242}`, 16 * time.Minute, true},
		{"waktu di masa depan", `{"at":%d,"why":"dead"}`, -time.Hour, false},
		{"tanpa waktu", `{"why":"dead"}`, 0, false},
		{"bukan json", `rusak`, 0, false},
	} {
		t.Run(c.name, func(t *testing.T) {
			o := testenv.NewOpsEnv(t, "")
			d := filepath.Join(o.Home, ".config", "macminiops")
			if err := os.MkdirAll(d, 0o700); err != nil {
				t.Fatal(err)
			}
			note := c.note
			if strings.Contains(note, "%d") {
				note = fmt.Sprintf(note, o.App.Now().Add(-c.ago).Unix())
			}
			if err := os.WriteFile(filepath.Join(d, "tun-setup.json"), []byte(note), 0o600); err != nil {
				t.Fatal(err)
			}
			_, out := o.GetJSON("/api/alerts")
			if got := strings.Contains(out, `"code":"tun.failed"`); got != c.want {
				t.Fatalf("alert=%v, should be %v: %s", got, c.want, out)
			}
			if strings.Contains(out, `"warp.autooff"`) {
				t.Fatalf("the system proxy should not be reported as off as well: %s", out)
			}
		})
	}
}

// Both outages can happen at the same time; one must not hide the other.
func TestBothOutagesAreShown(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	at := o.App.Now().Add(-time.Hour).Unix()
	writeWarpState(t, o.Home, fmt.Sprintf(`{"services":{},"last_off":{"off_at":%d}}`, at))
	if err := os.WriteFile(filepath.Join(o.Home, ".config", "macminiops", "tun-setup.json"), []byte(fmt.Sprintf(`{"at":%d,"why":"dead"}`, at)), 0o600); err != nil {
		t.Fatal(err)
	}
	var codes []string
	for _, f := range warp.Findings(warp.OutageNow(o.App)) {
		codes = append(codes, f.Code)
	}
	if fmt.Sprint(codes) != "[warp.autooff tun.failed]" {
		t.Fatal(codes)
	}
}

// The sentence from `lab tun setup` must be known to the catalog, so that the UI can translate it together with its cause.
func TestSetupResultsAreInTheCatalog(t *testing.T) {
	code, args := core.ErrCode("Semua aplikasi sekarang MATI dan aplikasi di Mac ini keluar tanpa proxy; sebabnya: koneksi yang dipilih tidak menjawab")
	if code != "err.tun.now_off" {
		t.Fatal(code)
	}
	if why, _ := core.ErrCode(args["reason"]); why != "err.tun.dead" {
		t.Fatal(args)
	}
}
