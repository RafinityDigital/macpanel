package tasks

import (
	"net/http"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Run: one time that a worker or cron job ran, as `macpanel worker|job runs --json` reports it (cli/labcli/taskhist.py).
type Run struct {
	Start  int64  `json:"start"`
	End    *int64 `json:"end"`
	Code   *int   `json:"code"`
	State  string `json:"state"`  // ok, failed, running, stopped (it was told to), cut (no end was written: power loss, kill -9)
	Output string `json:"output"` // the last output of a failed run
}

// RunHistory: one process; a --procs group has several.
type RunHistory struct {
	Name      string `json:"name"`
	Recording bool   `json:"recording"` // false: made before the history existed and not restarted since
	Now       int64  `json:"now"`
	Day       struct {
		Runs    int  `json:"runs"`
		Failed  int  `json:"failed"`
		Median  *int `json:"median"`
		Longest *int `json:"longest"`
	} `json:"day"`
	Runs []Run `json:"runs"`
}

// TaskRuns: when a task ran, for how long, and what a failed run printed. As closed as its log, because it holds pieces of it.
func TaskRuns(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AppLogOK(w, ss) {
		return
	}
	k, n, ok := taskName(w, r)
	if !ok {
		return
	}
	res := a.RunLab([]string{k, "runs", n, "--json"}, "")
	var d struct{ Tasks []RunHistory }
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &d) {
		core.WriteError(w, 404, "riwayat tidak tersedia")
		return
	}
	for i := range d.Tasks {
		if d.Tasks[i].Runs == nil {
			d.Tasks[i].Runs = []Run{}
		}
		for j := range d.Tasks[i].Runs {
			x := &d.Tasks[i].Runs[j]
			x.Output = core.CleanLog(x.Output)
		}
	}
	core.WriteJSON(w, 200, map[string]any{"tasks": d.Tasks})
}
