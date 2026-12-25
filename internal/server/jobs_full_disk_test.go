package server_test

import (
	"encoding/json"
	"strconv"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// The database refuses every write to the jobs table, as it does on a full disk. The command still runs, so the browser must be able to follow it.
func TestAJobCanBeFollowedOnAFullDisk(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.Stepup()
	for _, op := range []string{"INSERT", "UPDATE"} {
		if _, err := o.App.Store.DB.Exec("CREATE TRIGGER full_" + op + " BEFORE " + op + " ON jobs BEGIN SELECT RAISE(ABORT, 'database or disk is full'); END"); err != nil {
			t.Fatal(err)
		}
	}
	code, body := o.Post("/api/backups/run", `{}`)
	if code != 202 {
		t.Fatalf("%d %s", code, body)
	}
	id := testenv.JobID(t, body)
	o.WaitJob(id)
	code, body = o.GetJSON("/api/jobs/" + strconv.FormatInt(id, 10))
	var j store.JobRow
	if err := json.Unmarshal([]byte(body), &j); code != 200 || err != nil || j.ID != id || j.Status != "ok" || j.Output == "" {
		t.Fatalf("%d %s", code, body)
	}
	if code, body = o.GetJSON("/api/jobs/active"); code != 200 || body == "" || json.Unmarshal([]byte(body), &struct{ Jobs []store.JobRow }{}) != nil {
		t.Fatalf("%d %s", code, body)
	}
}
