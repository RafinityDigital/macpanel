package server_test

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Tailscale.app yang sedang tertutup: server harus meneruskan `app`, kalau tidak tab menulis "belum terpasang".
func TestTailscaleAppReachesTheBrowser(t *testing.T) {
	const closed = `"tailscale status") printf '{"formula":false,"app":true,"daemon_plist":false,"tailnet":null,"error":"tidak menjawab"}';;` + "\n"
	o := testenv.NewOpsEnv(t, strings.Replace(testenv.FakeSys, `"tailscale status")`, closed+`"tailscale status")`, 1))
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/tailscale", "")
	var d struct {
		Formula bool `json:"formula"`
		App     bool `json:"app"`
	}
	if err := json.Unmarshal([]byte(body), &d); code != 200 || err != nil {
		t.Fatalf("%d %v %s", code, err, body)
	}
	if d.Formula || !d.App {
		t.Fatalf("app tidak diteruskan: %s", body)
	}
}

// Tab Tailscale menampilkan perangkat; daftar yang gagal dibaca harus bisa dibedakan dari "tidak ada perangkat".
func TestTailscaleDevicesFollowStatus(t *testing.T) {
	const running = `"tailscale status") printf '{"formula":true,"daemon_plist":true,"tailnet":{"state":"Running","self_online":true,"peers":1,"peers_online":0,"health":[]},"error":null}';;` + "\n"
	const devices = `"tailscale devices") printf '{"devices":[{"name":"mini","dns":"mini.ts.net.","os":"macOS","ips":["100.64.0.10"],"online":true,"self":true},{"name":"jahat","ips":["8.8.8.8"]}],"error":null}';;` + "\n"
	const broken = `"tailscale devices") printf '{"devices":[],"error":"tailscale status timeout"}';;` + "\n"
	for name, c := range map[string]struct {
		fake   string
		n      int
		failed bool
	}{"terbaca": {running + devices, 1, false}, "gagal": {running + broken, 0, true}, "tidak tersambung": {"", 0, false}} {
		t.Run(name, func(t *testing.T) {
			// cabang yang lebih dulu di `case` menang atas balasan bawaan FakeSys
			o := testenv.NewOpsEnv(t, strings.Replace(testenv.FakeSys, `"tailscale status")`, c.fake+`"tailscale status")`, 1))
			code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/tailscale", "")
			var d struct {
				Devices []struct {
					Name string `json:"name"`
				} `json:"devices"`
				Failed bool `json:"devices_failed"`
			}
			if err := json.Unmarshal([]byte(body), &d); code != 200 || err != nil {
				t.Fatalf("%d %v %s", code, err, body)
			}
			if d.Devices == nil || len(d.Devices) != c.n || d.Failed != c.failed {
				t.Fatalf("perangkat: %+v", d)
			}
		})
	}
}
