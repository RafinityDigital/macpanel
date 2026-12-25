package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/system"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestAlertsCanBeReadAndTheirHistoryCleared(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$1 $2" in "service list") printf '[{"id":"redis","label":"Redis","state":"stopped","installed":true,"ctl":true,"optional":false}]';; *) echo ok;; esac`)
	if _, b := o.GetJSON("/api/alerts"); !strings.Contains(b, `"svc-redis"`) || strings.Contains(b, `"read":true`) {
		t.Fatalf("just appeared: %s", b)
	}
	if c, b := o.Post("/api/alerts/read", `{"id":"svc-redis"}`); c != 200 {
		t.Fatalf("marking as read: %d %s", c, b)
	}
	if _, b := o.GetJSON("/api/alerts"); !strings.Contains(b, `"read":true`) {
		t.Fatalf("already read: %s", b)
	}
	o.App.Store.TrackAlerts(o.Now().Unix(), []store.AlertNow{{ID: "svc-redis", Level: "bad", Body: `{"title":"Redis"}`}, {ID: "x", Level: "warn", Body: `{"title":"X"}`}})
	o.App.Store.TrackAlerts(o.Now().Unix(), []store.AlertNow{{ID: "svc-redis", Level: "bad", Body: `{"title":"Redis"}`}})
	o.Stepup()
	if c, b := o.Post("/api/alerts/history/clear", `{}`); c != 200 {
		t.Fatalf("clearing: %d %s", c, b)
	}
	if _, b := o.GetJSON("/api/alerts/history"); !strings.Contains(b, `"Redis"`) || strings.Contains(b, `"X"`) {
		t.Fatalf("what is active should still be there: %s", b)
	}
}

// A disk ejected from the panel is not a missing disk; an action that releases nothing records nothing.
func TestADiskReleasedFromThePanelIsRemembered(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$1 $2" in
"sys volumes") if [ -f "$HOME/lepas" ] || [ -f "$(dirname "$0")/lepas" ]; then printf '{"volumes":[{"name":"M","mount":"/System/Volumes/Data"}]}'; else printf '{"volumes":[{"name":"M","mount":"/System/Volumes/Data"},{"name":"U","mount":"/Volumes/U"}]}'; fi;;
"sys drive") [ "$4" = disk9s1 ] || touch "$(dirname "$0")/lepas"; echo ok;;
*) echo ok;; esac`)
	o.Stepup()
	o.GetJSON("/api/sys/volumes")
	run := func(id string) {
		c, b := o.Post("/api/sys/drive", `{"action":"eject","id":"`+id+`"}`)
		if c != 202 {
			t.Fatalf("eject: %d %s", c, b)
		}
		o.WaitJob(testenv.JobID(t, b))
	}
	run("disk9s1")
	if m := system.ReleasedVolumes(o.App); len(m) != 0 {
		t.Fatalf("nothing has been released yet: %v", m)
	}
	run("disk5s1")
	if m := system.ReleasedVolumes(o.App); len(m) != 1 || m["/Volumes/U"] == 0 {
		t.Fatalf("what was released should be recorded: %v", m)
	}
}
