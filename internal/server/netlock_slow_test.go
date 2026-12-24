package server_test

import (
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// stuck membuat `lab <cmd>` menggantung sampai release() dipanggil, menjalankannya lewat panel, dan menunggu sampai benar-benar berjalan.
func stuck(t *testing.T, cmd, path, body string) (post func(path, body string) chan int, release func(), done chan int) {
	t.Helper()
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	dir, real := t.TempDir(), o.App.LabBin
	started, let := filepath.Join(dir, "mulai"), filepath.Join(dir, "lepas")
	o.App.LabBin = filepath.Join(dir, "lab")
	sh := fmt.Sprintf("#!/bin/bash\nif [ \"$1 $2\" = %q ]; then touch %q; for ((i = 0; i < 600; i++)); do [ -e %q ] && break; sleep 0.05; done; fi\nexec %q \"$@\"\n", cmd, started, let, real)
	if err := os.WriteFile(o.App.LabBin, []byte(sh), 0o755); err != nil {
		t.Fatal(err)
	}
	post = func(path, body string) chan int {
		c := make(chan int, 1)
		go func() { code, _ := o.Post(path, body); c <- code }()
		return c
	}
	release = func() { _ = os.WriteFile(let, nil, 0o600) }
	done = post(path, body)
	for i := 0; i < 500; i++ {
		if _, err := os.Stat(started); err == nil {
			return post, release, done
		}
		time.Sleep(20 * time.Millisecond)
	}
	release()
	t.Fatalf("%s tidak pernah berjalan: %d", cmd, <-done)
	return nil, nil, nil
}

// Mengimpor akun, menyegarkan langganan, atau memasang paket DNS bisa berjalan bermenit-menit dan tidak menyentuh proxy sistem. Tombol yang mematikan
// proxy tidak boleh menunggunya.
func TestTurningTheProxyOffDoesNotWaitForSlowNetworkWork(t *testing.T) {
	acc := `"accounts":"trojan://pw@a.example:443"`
	for _, slow := range []struct{ cmd, path, body string }{
		{"egress add", "/api/egress/sources", `{"kind":"proxy","name":"A",` + acc + `}`},
		{"egress edit", "/api/egress/tor/edit", `{` + acc + `}`},
		{"egress server", "/api/egress/tor/servers", `{"op":"add",` + acc + `}`},
		{"egress pick", "/api/egress/tor/pick", `{"server":"auto"}`},
		{"egress refresh", "/api/egress/tor/refresh", `{}`},
		{"doh on", "/api/doh/on", `{"provider":"cloudflare","password":"x"}`},
	} {
		t.Run(slow.cmd, func(t *testing.T) {
			post, release, done := stuck(t, slow.cmd, slow.path, slow.body)
			for _, off := range [][2]string{{"/api/warp/sysproxy", `{"enabled":false}`}, {"/api/warp/disconnect", `{}`}} {
				select {
				case c := <-post(off[0], off[1]):
					if c != 200 {
						t.Errorf("%s: %d", off[0], c)
					}
				case <-time.After(10 * time.Second):
					t.Errorf("%s menunggu %q selesai", off[0], slow.cmd)
				}
			}
			release()
			if c := <-done; c != 200 {
				t.Errorf("%s: %d", slow.cmd, c)
			}
		})
	}
}

// Yang memang bisa menyalakan proxy lagi, atau memutuskan berdasarkan keadaan proxy, tetap bergiliran dengan tombol mati.
func TestChoosingAConnectionStillTakesTurnsWithTurningOff(t *testing.T) {
	for _, act := range []string{"use", "stop", "remove"} {
		post, release, done := stuck(t, "egress "+act, "/api/egress/tor/"+act, `{}`)
		off := post("/api/warp/sysproxy", `{"enabled":false}`)
		select {
		case <-off:
			t.Errorf("mematikan proxy menyela %q", act)
			off <- 200
		case <-time.After(time.Second):
		}
		release()
		if a, b := <-done, <-off; a != 200 || b != 200 {
			t.Errorf("%s: %d, off: %d", act, a, b)
		}
	}
}
