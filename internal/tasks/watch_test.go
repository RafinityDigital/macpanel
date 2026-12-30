package tasks

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

func feed(l ...Health) (Finding, bool) {
	t := track{}
	for _, h := range l {
		t = t.next(h)
	}
	return t.finding()
}

func worker(runs int, exit string) Health {
	return Health{Kind: "worker", Name: "queue", State: "jalan", Exit: exit, Runs: runs}
}

func cron(runs int, exit string, often bool) Health {
	return Health{Kind: "job", Name: "night", State: "terjadwal", Exit: exit, Runs: runs, Often: often}
}

func TestWhenIsATaskInTrouble(t *testing.T) {
	gone := Health{Kind: "job", Name: "night", State: "tidak dimuat", Exit: "-"}
	old := func(h Health) Health { h.Old = true; return h }
	for _, c := range []struct {
		why  string
		l    []Health
		code string // "" = nothing at all, "?..." = suspected, not reported yet
	}{
		{"a nightly job that worked", []Health{cron(1, "0", false)}, ""},
		{"a job that has never run", []Health{cron(0, "-", false)}, ""},
		{"a nightly job: one failure is enough", []Health{cron(1, "1", false)}, "task.cron"},
		{"and it stays while nothing runs", []Health{cron(1, "1", false), cron(1, "1", false), cron(1, "1", false)}, "task.cron"},
		{"until the next run works", []Health{cron(1, "1", false), cron(2, "0", false)}, ""},
		{"a job for every minute: the first failure is only noted", []Health{cron(9, "0", true), cron(10, "7", true)}, "?task.cron"},
		{"the same failure seen twice is still one failure", []Health{cron(10, "7", true), cron(10, "7", true)}, "?task.cron"},
		{"two failed runs in a row", []Health{cron(10, "7", true), cron(11, "7", true)}, "task.cron"},
		{"a success in between starts over", []Health{cron(10, "7", true), cron(11, "0", true), cron(12, "7", true)}, "?task.cron"},
		{"a worker that just runs", []Health{worker(1, "-"), worker(1, "-"), worker(1, "-")}, ""},
		{"a worker that finishes its work and is started again", []Health{worker(1, "0"), worker(5, "0"), worker(9, "0"), worker(12, "0")}, ""},
		{"a database that restarts: two samples with crashes", []Health{worker(1, "-"), worker(4, "1"), worker(7, "1"), worker(7, "1")}, "?task.loop"},
		{"it stops again and again", []Health{worker(1, "-"), worker(9, "1"), worker(20, "1"), worker(31, "1")}, "task.loop"},
		{"the same when a signal ends it (no exit code)", []Health{worker(1, "-"), worker(2, "-"), worker(3, "-"), worker(4, "-")}, "task.loop"},
		{"slowly, but still again and again", []Health{worker(1, "1"), worker(2, "1"), worker(2, "1"), worker(3, "1"), worker(3, "1"), worker(4, "1")}, "task.loop"},
		{"six quiet minutes later it is over", append([]Health{worker(1, "-"), worker(9, "1"), worker(20, "1"), worker(31, "1")}, worker(31, "1"), worker(31, "1"), worker(31, "1"), worker(31, "1"), worker(31, "1"), worker(31, "1")), ""},
		{"loaded again after an edit: the counter starts over", []Health{worker(40, "1"), worker(1, "-"), worker(1, "-")}, ""},
		{"the panel just started, the last exit code was bad: not known yet", []Health{worker(31, "1")}, "?task.loop"},
		{"not loaded in one sample: it is being edited", []Health{gone}, "?task.unloaded"},
		{"not loaded any more", []Health{gone, gone}, "task.unloaded"},
		{"loaded again", []Health{gone, gone, cron(0, "-", false)}, ""},
		{"it calls lab: known before its next run", []Health{old(cron(0, "-", false))}, "task.old"},
		{"its script goes on after that line and ends well", []Health{old(cron(3, "0", true))}, "task.old"},
		{"the reason, not only that it failed", []Health{old(cron(1, "1", false))}, "task.old"},
		{"a worker that calls lab", []Health{old(worker(1, "-"))}, "task.old"},
		{"changed to macpanel", []Health{old(cron(1, "0", false)), cron(1, "0", false)}, ""},
	} {
		f, sure := feed(c.l...)
		got := f.Code
		if !sure && got != "" {
			got = "?" + got
		}
		if got != c.code {
			t.Errorf("%s: %q, want %q", c.why, got, c.code)
		}
		if f.Code != "" && (f.ID == "" || f.Title == "" || f.Detail == "" || f.Args["name"] == "") {
			t.Errorf("%s: incomplete: %+v", c.why, f)
		}
	}
	f, _ := feed(worker(1, "-"), worker(9, "1"), worker(20, "1"), worker(31, "1"))
	if f.ID != "task-worker-queue" || f.Link != "#/tugas/worker" || f.Args["n"] != 30 || f.Args["m"] != 6 {
		t.Errorf("%+v", f)
	}
}

func TestASampleThatFailsChangesNothingAndOldOnesExpire(t *testing.T) {
	now := time.Unix(1_800_000_000, 0)
	a := &core.App{Home: t.TempDir(), Now: func() time.Time { return now }}
	if _, _, read := Findings(a); read {
		t.Error("nothing was sampled yet")
	}
	works := true
	l := []Health{cron(1, "1", false), {Kind: "job", Name: "day", State: "terjadwal", Exit: "3", Runs: 1, Often: true}}
	SetFetch(a, func() ([]Health, bool) { return l, works })
	Sample(a)
	sure, unsure, read := Findings(a)
	if !read || len(sure) != 1 || sure[0].ID != "task-job-night" || len(unsure) != 1 || unsure[0] != "task-job-day" {
		t.Fatalf("%+v %v %v", sure, unsure, read)
	}
	works = false
	l = nil
	Sample(a)
	if sure, _, read := Findings(a); !read || len(sure) != 1 {
		t.Error("a failed sample removed an alert")
	}
	now = now.Add(staleAfter + time.Second)
	if _, _, read := Findings(a); read {
		t.Error("an old sample still counts as known")
	}
	works = true
	Sample(a) // both were deleted or paused
	if sure, unsure, read := Findings(a); !read || len(sure)+len(unsure) != 0 {
		t.Errorf("%v %v %v", sure, unsure, read)
	}
}

func TestNoTasksNoProcess(t *testing.T) {
	a := &core.App{Home: t.TempDir(), LabBin: "/does/not/exist"}
	if l, ok := fetchLab(a); !ok || len(l) != 0 {
		t.Errorf("%v %v", l, ok)
	}
}
