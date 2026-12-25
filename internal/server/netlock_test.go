package server_test

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Turning off encrypted DNS or the system proxy brings the internet back: it must not queue behind an update or a restore that takes hours. Turning them on
// still queues.
func TestTurningNetworkOffDoesNotWaitForLongJobs(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	o.App.Mu.Lock()
	post := func(path, body string) chan int {
		done := make(chan int, 1)
		go func() { c, _ := o.Post(path, body); done <- c }()
		return done
	}
	for _, c := range [][2]string{{"/api/doh/off", `{}`}, {"/api/warp/sysproxy", `{"enabled":false}`}, {"/api/warp/strict", `{"enabled":false}`}} {
		select {
		case code := <-post(c[0], c[1]):
			if code != 200 {
				t.Errorf("%s: %d", c[0], code)
			}
		case <-time.After(4 * time.Second):
			o.App.Mu.Unlock()
			t.Fatalf("%s waits for another job to finish", c[0])
		}
	}
	on := post("/api/warp/sysproxy", `{"enabled":true}`)
	select {
	case <-on:
		t.Error("turning it on should still queue behind another job")
	case <-time.After(300 * time.Millisecond):
	}
	o.App.Mu.Unlock()
	if code := <-on; code != 200 {
		t.Errorf("on after its turn: %d", code)
	}
}
