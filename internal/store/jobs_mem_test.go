package store

import (
	"testing"
	"time"
)

// blockJobs makes the jobs table refuse writes the way a full disk does. The returned function makes room again.
func blockJobs(t *testing.T, st *Store) (free func()) {
	t.Helper()
	exec := func(q string) {
		if _, err := st.DB.Exec(q); err != nil {
			t.Fatal(err)
		}
	}
	for _, op := range []string{"INSERT", "UPDATE"} {
		exec("CREATE TRIGGER full_" + op + " BEFORE " + op + " ON jobs BEGIN SELECT RAISE(ABORT, 'database or disk is full'); END")
	}
	return func() { exec("DROP TRIGGER full_INSERT"); exec("DROP TRIGGER full_UPDATE") }
}

func TestAJobThatTheDatabaseCannotStoreCanBeFollowed(t *testing.T) {
	st, now := newTestStore(t), time.Unix(1_700_000_000, 0)
	free := blockJobs(t, st)
	id := st.AddJob("admin", "clean_run ", JobQueued, "", 0, now)
	if id <= memJobBase {
		t.Fatalf("number %d: the browser needs one that it can ask for", id)
	}
	if a := st.ActiveJobs(); len(a) != 1 || a[0].ID != id || a[0].Status != JobQueued {
		t.Fatalf("active: %+v", a)
	}
	st.MarkJobStarted(id, now.Add(time.Second))
	st.SetJobProgress(id, "halfway")
	if j := st.GetJob(id); j == nil || j.Status != JobRunning || j.Output != "halfway" || j.Started != now.Unix()+1 || j.User != "admin" {
		t.Fatalf("while running: %+v", j)
	}
	if ok, _ := st.DeleteJob(id); ok {
		t.Fatal("a running job must not be deleted")
	}

	free() // the job itself made room
	st.FinishJob(id, "ok", 0, "4 GB freed", now.Add(time.Minute))
	if j := st.GetJob(id); j == nil || j.Status != "ok" || j.Output != "4 GB freed" || j.Ended != now.Unix()+60 {
		t.Fatalf("the number must stay valid after the job: %+v", j)
	}
	st.SetJobProgress(id, "too late")
	if j := st.GetJob(id); j.Output != "4 GB freed" {
		t.Fatalf("progress after the end: %q", j.Output)
	}
	if a := st.ActiveJobs(); len(a) != 0 {
		t.Fatalf("still active: %+v", a)
	}
	st.AddJob("admin", "other", "ok", "", 0, now) // saves whatever is left; this one was saved already
	pg, err := st.JobsPage(PageReq{Limit: 10})
	if err != nil || pg.Total != 2 || pg.Rows[1].Action != st.mem.rows[id].Action || pg.Rows[1].Status != "ok" {
		t.Fatalf("history: %+v %v", pg, err)
	}
	if ok, err := st.DeleteJob(id); !ok || err != nil || st.GetJob(id) != nil {
		t.Fatalf("delete: %v %v", ok, err)
	}
}

func TestAResultThatTheDatabaseCannotStoreIsNotShownAsRunning(t *testing.T) {
	st, now := newTestStore(t), time.Unix(1_700_000_000, 0)
	id := st.AddJob("admin", "backup_run", JobRunning, "", 0, now)
	free := blockJobs(t, st)
	st.FinishJob(id, "gagal", 1, "lab: no space left", now.Add(time.Minute))
	if j := st.GetJob(id); j.Status != "gagal" || j.Code != 1 || j.Output != "lab: no space left" {
		t.Fatalf("%+v", j)
	}
	if a := st.ActiveJobs(); len(a) != 0 {
		t.Fatalf("still active: %+v", a)
	}
	if pg, err := st.JobsPage(PageReq{Limit: 10}); err != nil || pg.Rows[0].Status != "gagal" || pg.Rows[0].Reason != "lab: no space left" {
		t.Fatalf("history: %+v %v", pg, err)
	}

	free()
	st.AddJob("admin", "clean_run", JobRunning, "", 0, now)
	var status, out string
	if err := st.DB.QueryRow("SELECT status, output FROM jobs WHERE id=?", id).Scan(&status, &out); err != nil || status != "gagal" || out != "lab: no space left" {
		t.Fatalf("not written once there was room: %q %q %v", status, out, err)
	}
	if _, ok := st.mem.get(id); ok {
		t.Fatal("still in memory")
	}
}

func TestFinishedJobsInMemoryAreLimited(t *testing.T) {
	st, now := newTestStore(t), time.Unix(1_700_000_000, 0)
	blockJobs(t, st)
	running := st.AddJob("admin", "long", JobRunning, "", 0, now)
	first := st.AddJob("admin", "x", "ok", "", 0, now)
	for range memJobKeep {
		st.AddJob("admin", "x", "ok", "", 0, now)
	}
	if st.GetJob(first) != nil || st.GetJob(running) == nil || len(st.mem.list(false)) != memJobKeep {
		t.Fatalf("%d finished jobs in memory, at most %d; a running one always stays", len(st.mem.list(false)), memJobKeep)
	}
}

// A migration that is added to one of the lists has to run by itself.
func TestEveryMigrationRuns(t *testing.T) {
	st := newTestStore(t)
	for _, m := range migrations() {
		if _, err := st.DB.Exec(m); err == nil {
			t.Errorf("had not run: %s", m)
		}
	}
	if n := len(migrations()); n < len(HWMigrations)+len(SessionMigrations)+1 {
		t.Fatalf("%d migrations", n)
	}
}
