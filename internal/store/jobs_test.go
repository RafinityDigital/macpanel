package store

import (
	"os"
	"regexp"
	"strings"
	"testing"
	"time"
)

func TestCompactProgressKeepsOneLinePerLayerAndNonLayerLines(t *testing.T) {
	raw, err := os.ReadFile("testdata/pull-sample.txt")
	if err != nil {
		t.Fatal(err)
	}
	in := string(raw)
	out := CompactProgress(in)
	if len(out)*5 > len(in) {
		t.Fatalf("compaction is less than 5x: %d -> %d", len(in), len(out))
	}
	seen := map[string]int{}
	for _, l := range strings.Split(out, "\n") {
		if m := layerRE.FindStringSubmatch(l); m != nil {
			seen[m[1]]++
		}
	}
	for id, n := range seen {
		if n != 1 {
			t.Errorf("layer %s appears %d times", id, n)
		}
	}
	lastOf := map[string]string{}
	for _, l := range strings.Split(in, "\n") {
		if m := layerRE.FindStringSubmatch(l); m != nil {
			lastOf[m[1]] = l
		}
	}
	kept := map[string]string{}
	for _, l := range strings.Split(out, "\n") {
		if m := layerRE.FindStringSubmatch(l); m != nil {
			kept[m[1]] = l
		}
	}
	for id, l := range lastOf {
		if kept[id] != l {
			t.Errorf("layer %s: kept %q, should be the last state %q", id, kept[id], l)
		}
	}
	if !strings.Contains(out, "Image phpmyadmin:5.2.3 Pulling") {
		t.Error("a non-layer line is missing")
	}
	if strings.Count(in, "\n")-strings.Count(out, "\n") < 100 {
		t.Error("no line was dropped")
	}
	if got := CompactProgress(out); got != out {
		t.Error("not idempotent")
	}
}

func TestCompactProgressLeavesOtherOutputAlone(t *testing.T) {
	for _, s := range []string{"", "satu baris", "OK: terpasang\nsite aktif\n", " abcdef123456 bukan layer docker\nx"} {
		if got := CompactProgress(s); got != s {
			t.Errorf("%q changed to %q", s, got)
		}
	}
}

func TestJobLifecycleQueueRunFinish(t *testing.T) {
	st := newTestStore(t)
	t0 := time.Unix(1_700_000_000, 0)
	id := st.AddJob("u", "docker_app_install x", JobQueued, "", 0, t0)
	if j := st.GetJob(id); j.Status != JobQueued || j.Started != 0 || j.Ended != 0 {
		t.Fatalf("antre: %+v", j)
	}
	st.SetJobProgress(id, "tidak boleh tersimpan: belum berjalan")
	if j := st.GetJob(id); j.Output != "" {
		t.Fatal("progress was saved although the job is still queued")
	}
	st.MarkJobStarted(id, t0.Add(30*time.Second))
	if j := st.GetJob(id); j.Status != JobRunning || j.Started != t0.Add(30*time.Second).Unix() {
		t.Fatalf("running: %+v", j)
	}
	st.SetJobProgress(id, "Downloading 5MB")
	act := st.ActiveJobs()
	if len(act) != 1 || act[0].ID != id || act[0].Output != "" {
		t.Fatalf("active should contain one job without output: %+v", act)
	}
	st.FinishJob(id, "ok", 0, "selesai", t0.Add(90*time.Second))
	j := st.GetJob(id)
	if j.Status != "ok" || j.Ended != t0.Add(90*time.Second).Unix() || j.Output != "selesai" || j.Size != len("selesai") {
		t.Fatalf("selesai: %+v", j)
	}
	st.SetJobProgress(id, "terlambat")
	if st.GetJob(id).Output != "selesai" {
		t.Fatal("late progress overwrote the final result")
	}
	st.MarkJobStarted(id, t0.Add(99*time.Second))
	if st.GetJob(id).Status != "ok" {
		t.Fatal("a finished job was brought back to life")
	}
	if len(st.ActiveJobs()) != 0 {
		t.Fatal("a finished job is still active")
	}
}

func TestActiveJobsAreInTurnOrderAndIncludeQueued(t *testing.T) {
	st := newTestStore(t)
	t0 := time.Unix(1_700_000_000, 0)
	first := st.AddJob("u", "a", JobRunning, "", 0, t0)
	second := st.AddJob("u", "b", JobQueued, "", 0, t0)
	st.AddJob("u", "selesai", "ok", "", 0, t0)
	act := st.ActiveJobs()
	if len(act) != 2 || act[0].ID != first || act[1].ID != second || act[0].Status != JobRunning || act[1].Status != JobQueued {
		t.Fatalf("wrong queue order or content: %+v", act)
	}
}

func TestJobListOmitsOutputButKeepsSize(t *testing.T) {
	st := newTestStore(t)
	id := st.AddJob("u", "a", "ok", strings.Repeat("x", 5000), 0, time.Unix(1_700_000_000, 0))
	pg, err := st.JobsPage(PageReq{Limit: 10})
	if err != nil || len(pg.Rows) != 1 {
		t.Fatal(err, pg)
	}
	if pg.Rows[0].Output != "" || pg.Rows[0].Size != 5000 || pg.Rows[0].ID != id {
		t.Fatalf("%+v", pg.Rows[0])
	}
	if st.GetJob(id).Output == "" {
		t.Fatal("the detail should contain the output")
	}
}

func TestInstantJobsHaveStartAndEnd(t *testing.T) {
	st := newTestStore(t)
	t0 := time.Unix(1_700_000_000, 0)
	j := st.GetJob(st.AddJob("u", "a", "gagal", "x", 1, t0))
	if j.Started != t0.Unix() || j.Ended != t0.Unix() {
		t.Fatalf("%+v", j)
	}
}

func TestStaleJobsIncludeQueued(t *testing.T) {
	st := newTestStore(t)
	t0 := time.Unix(1_700_000_000, 0)
	a := st.AddJob("u", "a", JobQueued, "", 0, t0)
	b := st.AddJob("u", "b", JobRunning, "", 0, t0)
	c := st.AddJob("u", "c", "ok", "", 0, t0)
	st.MarkStaleJobs(t0.Add(time.Minute))
	for _, id := range []int64{a, b} {
		if j := st.GetJob(id); j.Status != "terputus" || j.Ended == 0 {
			t.Errorf("%+v", j)
		}
	}
	if st.GetJob(c).Status != "ok" {
		t.Error("a finished job was marked as interrupted as well")
	}
}

func TestPruneKeepsQueuedJobs(t *testing.T) {
	st := newTestStore(t)
	old := time.Unix(1_000_000_000, 0)
	q := st.AddJob("a", "antre-lama", JobQueued, "", 0, old)
	for i := 0; i < 5; i++ {
		st.AddJob("a", "selesai", "ok", "", 0, old)
	}
	if _, err := st.PruneJobs(time.Unix(1_700_000_000, 0).Unix(), 1); err != nil {
		t.Fatal(err)
	}
	if st.GetJob(q) == nil {
		t.Fatal("a queued job was deleted")
	}
}

var _ = regexp.MustCompile

// A webhook that was cut off because the panel stopped used to say "running" forever on the Webhook page.
func TestStaleJobsClearRunningHook(t *testing.T) {
	st := newTestStore(t)
	for _, s := range []string{"a", "b"} {
		if err := st.PutHook(&Hook{Site: s, SecretEnc: []byte("x"), Branch: "main", Steps: []string{"pull"}, Enabled: true}); err != nil {
			t.Fatal(err)
		}
	}
	st.SetHookLast("a", 5, JobRunning)
	st.SetHookLast("b", 5, "ok")
	st.MarkStaleJobs(time.Unix(10, 0))
	if a, b := st.GetHook("a").LastResult, st.GetHook("b").LastResult; a != "terputus" || b != "ok" {
		t.Fatalf("a=%q b=%q", a, b)
	}
}
