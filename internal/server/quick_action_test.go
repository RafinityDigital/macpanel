package server_test

import (
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// A quick action that came in while a long action was running used to wait until that finished (up to 30 minutes) without any explanation, and then ran even if
// the page had been closed: a site was deleted long after its owner thought the button did not work.
func TestQuickActionGivesUpInsteadOfRunningLongAfterItWasAsked(t *testing.T) {
	old := core.QuickWait
	t.Cleanup(func() { core.QuickWait = old })
	core.QuickWait = 300 * time.Millisecond
	o := testenv.NewOpsEnv(t, `[ "$1 $2" = "update apply" ] && sleep 4; echo ok`)
	o.App.LongTimeout = 20 * time.Second
	o.Stepup()
	o.App.StartAsync(&store.Session{User: "admin", Role: "admin"}, "127.0.0.1", "update_apply", "semua", []string{"update", "apply"}, "")
	for !strings.Contains(o.Calls(), "[update][apply]") {
		time.Sleep(20 * time.Millisecond)
	}
	for _, r := range [][2]string{{"/api/sites/demo/remove", `{"confirm":"demo"}`}, {"/api/sites/demo/auth/users", `{"user":"tim","password":"kata-sandi-1"}`}, {"/api/db/mysql/proj/passwd", `{"confirm":"proj","password":"kata-sandi-panjang-123"}`}} {
		if c, b := o.Post(r[0], r[1]); c != 409 || !strings.Contains(b, "err.core.busy") {
			t.Errorf("%s: %d %s", r[0], c, b)
		}
	}
	if _, b := o.GetJSON("/api/jobs"); strings.Contains(b, "site_remove") {
		t.Errorf("an action that was not run is recorded as a job: %s", b)
	}
	o.App.BG.Wait()
	if strings.Contains(o.Calls(), "[remove]") {
		t.Error("the site was still deleted later")
	}
	core.QuickWait = 5 * time.Second
	if c, b := o.Post("/api/sites/demo/remove", `{"confirm":"demo"}`); c != 200 {
		t.Errorf("should work again after the long action finished: %d %s", c, b)
	}
}
