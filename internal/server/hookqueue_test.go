package server_test

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// A push that arrived while a deploy was running, or within the minimum gap, used to be dropped: the site stayed on the old commit until the next push.
func TestWebhookRemembersOnePushWhileBusy(t *testing.T) {
	old := deploy.HookWait
	t.Cleanup(func() { deploy.HookWait = old })
	waits := make(chan time.Duration, 10)
	release := make(chan struct{})
	deploy.HookWait = func(d time.Duration) { waits <- d; <-release }

	o := testenv.NewOpsEnv(t, "")
	o.App.LongTimeout = 20 * time.Second
	sec := testenv.SetupHook(t, o)
	runs := func() int { return strings.Count(o.Calls(), "CALL:[deploy][run][demo]") }
	send := func(n int) string {
		body := fmt.Sprintf(`{"ref":"refs/heads/main","after":"%07x"}`, n)
		w := o.Hook("demo", body, testenv.Sign(sec, body), "push", fmt.Sprintf("q%d", n), "1.1.1.1")
		if w.Code != 202 {
			t.Fatalf("push %d: %d %s", n, w.Code, w.Body.String())
		}
		return w.Body.String()
	}

	o.App.Mu.Lock() // another job holds the turn: the first deploy is recorded as running but has not finished
	var first struct{ Job int64 }
	if json.Unmarshal([]byte(send(1)), &first); first.Job == 0 {
		t.Fatal("the first push should become a job")
	}
	for n := 2; n <= 4; n++ {
		if r := send(n); !strings.Contains(r, "queued") {
			t.Fatalf("push %d while busy should be remembered: %s", n, r)
		}
	}
	o.App.Mu.Unlock()
	if d := <-waits; d != deploy.HookMinGap {
		t.Fatalf("the follow-up deploy should respect the gap, waits %v", d)
	}
	if runs() != 1 {
		t.Fatalf("the follow-up ran before its gap was over: %d", runs())
	}
	close(release)
	o.App.BG.Wait()
	if runs() != 2 {
		t.Fatalf("three pushes while busy = exactly ONE follow-up deploy, got %d runs", runs())
	}
	if j := o.Do("GET", "/api/jobs", "", o.Cookie, "", nil).Body.String(); !strings.Contains(j, "0000004") || strings.Contains(j, "0000003") {
		t.Errorf("the follow-up should carry the newest commit: %s", j)
	}

	// Within the minimum gap after it finished: remembered as well. A webhook that is turned off while waiting does not run.
	release = make(chan struct{})
	if r := send(5); !strings.Contains(r, "queued") {
		t.Fatalf("push within the gap: %s", r)
	}
	<-waits
	o.Stepup()
	o.Post("/api/sites/demo/hook", `{"enabled":false,"branch":"main","steps":["git_pull"]}`)
	close(release)
	o.App.BG.Wait()
	if runs() != 2 {
		t.Fatalf("the webhook was turned off, but the deploy still ran")
	}
}
