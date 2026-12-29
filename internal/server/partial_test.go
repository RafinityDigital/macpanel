package server_test

import (
	"testing"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// `macpanel clean ... --apply`, `macpanel pkg autoremove`, `macpanel update apply`, `macpanel restore apply` and `macpanel backup run` exit with code 3 when some items failed. Shown as
// "failed", this makes people think that nothing changed and repeat an action that was already partly done.
func TestPartialExitCodeIsShownAsPartial(t *testing.T) {
	o := testenv.NewOpsEnv(t, "exit 3")
	ss := &store.Session{User: "admin"}
	for action, want := range map[string]string{
		"clean_run": store.JobPartial, "clean_installers": store.JobPartial, "clean_purge": store.JobPartial, "clean_agents": store.JobPartial,
		"clean_optimize": store.JobPartial, "clean_apps": store.JobPartial, "pkg_autoremove": store.JobPartial,
		"update_apply": store.JobPartial, "restore_run": store.JobPartial, "backup_run": store.JobPartial,
		"clean_scan": "gagal", "db_upgrade": "gagal", // code 3 without the meaning "partial"
	} {
		if j := o.WaitJob(o.App.StartAsync(ss, "-", action, "x", []string{"x"}, "")); j.Status != want {
			t.Errorf("%s with code 3: %q, should be %q", action, j.Status, want)
		}
	}
}
