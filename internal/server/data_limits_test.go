package server_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/databases"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const slowLab = "sleep 1\necho SELESAI\n"

// A dump grows with its data, and deleting a database always makes a dump first. With the limit for quick actions (2 minutes) a large database could never be
// dumped or deleted from the panel: the process was killed with SIGKILL halfway and the result was "timeout".
func TestDumpAndDropOutliveTheQuickActionLimit(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.SetLab(slowLab)
	o.Stepup()
	o.App.Timeout = 200 * time.Millisecond
	for _, c := range [][2]string{
		{"/api/db/mariadb/toko/dump", `{}`},
		{"/api/db/pgsql/toko/drop", `{"confirm":"toko"}`},
	} {
		if code, b := o.Post(c[0], c[1]); code != 200 || !strings.Contains(b, "SELESAI") {
			t.Errorf("%s was cut off by the quick action limit: %d %s", c[0], code, b)
		}
	}
}

// A backup to a slow USB disk, moving ten backups and loading a large dump may legitimately take more than 30 minutes. Past that limit the process was killed
// with SIGKILL: a backup from the panel never finished, and a database was left half loaded.
func TestBackupAndRestoreJobsOutliveTheOrdinaryLimit(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.SetLab(slowLab)
	o.Stepup()
	o.App.LongTimeout = 200 * time.Millisecond
	dump := "toko-mariadb-20260101-020000.sql.gz"
	if err := os.MkdirAll(databases.DumpDir(o.App), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(databases.DumpDir(o.App), dump), []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	for _, c := range [][2]string{
		{"/api/backups/run", `{}`},
		{"/api/backups/move", `{"names":["20260101-020000"]}`},
		{"/api/restore/check", `{"loc":"internal","name":"20260101-020000"}`},
		{"/api/db/mariadb/toko/restore", `{"file":"` + dump + `"}`},
	} {
		if code, b := o.Post(c[0], c[1]); code != 202 {
			t.Fatalf("%s: %d %s", c[0], code, b)
		}
	}
	o.App.BG.Wait()
	if _, b := o.GetJSON("/api/jobs"); strings.Contains(b, "timeout") || strings.Count(b, `"ok"`) < 4 {
		t.Fatalf("the job was cut off by the ordinary limit: %s", b)
	}
}
