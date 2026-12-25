package server_test

import (
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Switching a database version and moving the Docker data may legitimately take longer than LongTimeout. Past that limit the process is killed with SIGKILL, so
// its automatic rollback has no chance to run: the database is left frozen or stopped, Docker is left stopped.
func TestCutoverJobsOutliveTheOrdinaryLimit(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.SetLab("sleep 1\necho SELESAI\n")
	o.App.LongTimeout = 200 * time.Millisecond
	o.Stepup()
	for _, c := range [][2]string{
		{"/api/db/pgsql/upgrade", `{"version":"18","mode":"switch","confirm":"postgresql@18"}`},
		{"/api/docker/location/move", `{"target":"internal"}`},
	} {
		if code, b := o.Post(c[0], c[1]); code != 202 {
			t.Fatalf("%s: %d %s", c[0], code, b)
		}
	}
	o.App.BG.Wait()
	if _, b := o.GetJSON("/api/jobs"); strings.Contains(b, "timeout") || strings.Count(b, `"ok"`) < 2 {
		t.Fatalf("the job was cut off by the ordinary limit: %s", b)
	}
}
