package tasks

import (
	"context"
	"encoding/json"
	"fmt"
	"maps"
	"path/filepath"
	"slices"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// Every minute the panel asks launchd how the workers and cron jobs are doing, so that a job that fails every night, or a worker that dies again and again, is
// noticed without opening its log. launchd only knows the last exit code and a run counter; the rest is derived here by comparing samples.

const (
	WatchEvery = time.Minute
	staleAfter = 5 * time.Minute
	window     = 6 // samples of a worker that are remembered
	loopFrom   = 3 // so many of them with a crash = it keeps stopping; a database that restarts takes the workers down in one or two
	lostFrom   = 2 // samples in a row in which launchd does not know the task (it is reloaded in between when it is edited)
)

// Health: one task as `macpanel sys tasks` reports it.
type Health struct {
	Kind  string `json:"kind"`
	Name  string `json:"name"`
	State string `json:"state"`
	Exit  string `json:"exit"` // "-" = never ended, or ended by a signal
	Runs  int    `json:"runs"`
	Often bool   `json:"often"` // a cron job that runs more than once an hour
	Old   bool   `json:"old"`   // still calls `lab`, a name that ended in 1.13.0
}

// track: what is remembered of a task between samples.
type track struct {
	last  Health
	known bool
	drops []int // worker: crashes between two samples, the newest last
	fails int   // cron: failed runs in a row
	lost  int   // samples in a row in which launchd did not know it
}

func (t track) next(h Health) track {
	n := track{last: h, known: true}
	if h.State == "tidak dimuat" {
		n.lost = t.lost + 1
		return n
	}
	again := 0 // runs since the previous sample; the counter starts over when a task is loaded again
	if t.known && h.Runs > t.last.Runs {
		again = h.Runs - t.last.Runs
	}
	if h.Kind == "worker" {
		if t.known {
			if h.Exit == "0" { // it finished its work and was started again, e.g. queue:work --max-time
				again = 0
			}
			n.drops = append(slices.Clone(t.drops), again)
			n.drops = n.drops[max(0, len(n.drops)-window):]
		}
		return n
	}
	switch {
	case h.Exit == "0" || h.Exit == "-":
	case t.fails == 0:
		n.fails = 1
	default:
		n.fails = t.fails + again
	}
	return n
}

// Finding: an alert to be (overview turns it into one). Title and Detail are the Indonesian fallback, Code and Args the translation.
type Finding struct {
	ID, Title, Detail, Link, Code string
	Args                          map[string]any
}

// finding: what is wrong with this task. sure=false: it looks wrong, but has not been seen often enough yet to say so.
func (t track) finding() (f Finding, sure bool) {
	h := t.last
	f = Finding{ID: "task-" + h.Kind + "-" + h.Name, Link: "#/tugas/" + h.Kind, Args: map[string]any{"name": h.Name}}
	if t.lost > 0 {
		f.Code, f.Title = "task.unloaded", h.Name+" tidak dimuat oleh macOS"
		f.Detail = "Tidak berjalan sampai dimuat lagi. Buka Worker dan cron, lalu tekan tombol mulai ulang atau jalankan."
		return f, t.lost >= lostFrom
	}
	if h.Old { // whatever its exit code says: a script goes on after the line that failed
		f.Code, f.Title = "task.old", h.Name+" memanggil perintah yang sudah berhenti"
		f.Detail = "Masih memanggil lab, nama lama perintah macpanel, jadi bagian itu gagal sejak versi 1.13.0. Buka Worker dan cron, lalu ganti lab dengan macpanel."
		return f, true
	}
	if h.Kind == "job" {
		if t.fails == 0 {
			return Finding{}, false
		}
		f.Code, f.Title, f.Detail = "task.cron", "Cron "+h.Name+" gagal", "Jalan terakhirnya berakhir dengan kode "+h.Exit+". Buka Log untuk melihat sebabnya."
		f.Args["code"] = h.Exit
		return f, t.fails > 1 || !h.Often // for a job that runs all day one failure can be a passing one
	}
	bad, total := 0, 0
	for _, n := range t.drops {
		total += n
		if n > 0 {
			bad++
		}
	}
	if bad == 0 && (len(t.drops) == window || h.Exit == "0" || h.Exit == "-") {
		return Finding{}, false
	}
	f.Code, f.Title, f.Detail = "task.loop", "Worker "+h.Name+" terus berhenti", fmt.Sprintf("Berhenti %d kali dalam %d menit terakhir. Buka Log untuk melihat sebabnya.", total, window)
	f.Args["n"], f.Args["m"] = total, window
	return f, bad >= loopFrom
}

type watch struct {
	mu     sync.Mutex
	at     time.Time // the last sample that worked
	tracks map[string]track
	fetch  func() ([]Health, bool)
}

func watchOf(a *core.App) *watch { return core.Local[watch](a, "tasks") }

// SetFetch replaces the source of the samples (tests).
func SetFetch(a *core.App, f func() ([]Health, bool)) {
	x := watchOf(a)
	x.mu.Lock()
	x.fetch = f
	x.mu.Unlock()
}

// fetchLab: false = the state could not be read.
func fetchLab(a *core.App) ([]Health, bool) {
	if files, _ := filepath.Glob(filepath.Join(a.Home, "Library/LaunchAgents/com.lab.*.plist")); len(files) == 0 {
		return nil, true // nothing to ask about
	}
	res := a.RunLabTimeout([]string{"sys", "tasks"}, "", 30*time.Second)
	var d struct{ Tasks []Health }
	ok := res.Code == 0 && json.Unmarshal([]byte(res.Out), &d) == nil
	return d.Tasks, ok
}

// Sample takes one sample. When that fails, nothing changes: not being able to look does not mean that all is well.
func Sample(a *core.App) {
	x := watchOf(a)
	x.mu.Lock()
	f := x.fetch
	x.mu.Unlock()
	if f == nil {
		f = func() ([]Health, bool) { return fetchLab(a) }
	}
	l, ok := f()
	if !ok {
		return
	}
	x.mu.Lock()
	defer x.mu.Unlock()
	now := map[string]track{} // a task that was deleted or paused is forgotten
	for _, h := range l {
		k := h.Kind + "/" + h.Name
		now[k] = x.tracks[k].next(h)
	}
	x.tracks, x.at = now, a.Now()
}

func RunWatch(ctx context.Context, a *core.App) {
	Sample(a)
	tk := time.NewTicker(WatchEvery)
	defer tk.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-tk.C:
			Sample(a)
		}
	}
}

// Findings returns the alerts, the IDs that look wrong but are not certain yet (an alert that was already reported stays while it is on that list), and whether
// there is a recent sample at all.
func Findings(a *core.App) (sure []Finding, unsure []string, read bool) {
	x := watchOf(a)
	x.mu.Lock()
	defer x.mu.Unlock()
	if x.at.IsZero() || a.Now().Sub(x.at) > staleAfter {
		return nil, nil, false
	}
	for _, k := range slices.Sorted(maps.Keys(x.tracks)) {
		if f, ok := x.tracks[k].finding(); ok {
			sure = append(sure, f)
		} else if f.ID != "" {
			unsure = append(unsure, f.ID)
		}
	}
	return sure, unsure, true
}
