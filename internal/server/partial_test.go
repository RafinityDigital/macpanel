package server_test

import (
	"testing"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// `lab clean ... --apply`, `lab pkg autoremove`, `lab update apply`, `lab restore apply`, dan `lab backup run` keluar dengan kode 3 bila sebagian item gagal.
// Ditampilkan sebagai "gagal", orang mengira tidak ada yang berubah lalu mengulang aksi yang sebagian sudah terjadi.
func TestPartialExitCodeIsShownAsPartial(t *testing.T) {
	o := testenv.NewOpsEnv(t, "exit 3")
	ss := &store.Session{User: "admin"}
	for action, want := range map[string]string{
		"clean_run": store.JobPartial, "clean_installers": store.JobPartial, "clean_purge": store.JobPartial, "clean_agents": store.JobPartial,
		"clean_optimize": store.JobPartial, "clean_apps": store.JobPartial, "pkg_autoremove": store.JobPartial,
		"update_apply": store.JobPartial, "restore_run": store.JobPartial, "backup_run": store.JobPartial,
		"clean_scan": "gagal", "db_upgrade": "gagal", // kode 3 tanpa arti "sebagian"
	} {
		if j := o.WaitJob(o.App.StartAsync(ss, "-", action, "x", []string{"x"}, "")); j.Status != want {
			t.Errorf("%s dengan kode 3: %q, harus %q", action, j.Status, want)
		}
	}
}
