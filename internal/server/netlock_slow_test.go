package server_test

import (
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// stuck makes `lab <cmd>` hang until release() is called, runs it through the panel and waits until it is really running.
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
	t.Fatalf("%s never ran: %d", cmd, <-done)
	return nil, nil, nil
}

// Importing accounts, refreshing a subscription or installing the DNS package can run for minutes and does not touch the system proxy. The button that turns
// the proxy off must not wait for it.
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
					t.Errorf("%s waits for %q to finish", off[0], slow.cmd)
				}
			}
			release()
			if c := <-done; c != 200 {
				t.Errorf("%s: %d", slow.cmd, c)
			}
		})
	}
}

// What can turn the proxy on again, or decides based on the state of the proxy, still takes turns with the off button.
func TestChoosingAConnectionStillTakesTurnsWithTurningOff(t *testing.T) {
	for _, act := range []string{"use", "stop", "remove"} {
		post, release, done := stuck(t, "egress "+act, "/api/egress/tor/"+act, `{}`)
		off := post("/api/warp/sysproxy", `{"enabled":false}`)
		select {
		case <-off:
			t.Errorf("turning the proxy off interrupts %q", act)
			off <- 200
		case <-time.After(time.Second):
		}
		release()
		if a, b := <-done, <-off; a != 200 || b != 200 {
			t.Errorf("%s: %d, off: %d", act, a, b)
		}
	}
}
