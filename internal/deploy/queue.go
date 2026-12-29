package deploy

import (
	"net/http"
	"regexp"
	"strconv"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// QueueJob: one failed job of a Laravel site. Its data is never read, only its class name and the first line of the error.
type QueueJob struct {
	ID    string `json:"id"`
	Job   string `json:"job"`
	Queue string `json:"queue"`
	At    int64  `json:"at"`
	Why   string `json:"why"`
}

// QueueError: an error from the log of the app; the same one is counted once.
type QueueError struct {
	Level string `json:"level"`
	Text  string `json:"text"`
	N     int    `json:"n"`
	At    int64  `json:"at"`
}

// QueueInfo: the answer of GET /api/sites/{name}/queue.
type QueueInfo struct {
	Connection  string       `json:"connection"`
	Driver      string       `json:"driver"`
	Failed      []QueueJob   `json:"failed"`
	Total       int          `json:"total"`
	Waiting     *int         `json:"waiting"` // nil = could not be counted
	Error       string       `json:"error"`   // vendor | boot | failed
	Workers     []string     `json:"workers"`
	WorkerState string       `json:"worker_state"`
	Errors      []QueueError `json:"errors"`
}

var (
	jobIDRE   = regexp.MustCompile(`^([0-9]{1,18}|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12})$`)
	queueErrs = map[string]bool{"": true, "vendor": true, "boot": true, "failed": true}
)

const queueMaxIDs = 50 // same as MAX_IDS in cli/labcli/laravelqueue.py

// Queue: GET /api/sites/{name}/queue. Messages of an app can hold data of its visitors: the same rule as for its log.
func Queue(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, false)
	if !ok || !core.AppLogOK(w, ss) || !a.NotForCopy(w, name) {
		return
	}
	var q QueueInfo
	if out, ok := a.LabData([]string{"laravel", "queue", "show", name}, 60*time.Second, &q); !ok {
		msg := labMsg(out)
		if msg == "" {
			msg = "gagal membaca antrean"
		}
		core.WriteError(w, 502, msg)
		return
	}
	if !queueErrs[q.Error] {
		q.Error = "boot"
	}
	jobs := []QueueJob{}
	for _, j := range q.Failed {
		if jobIDRE.MatchString(j.ID) {
			j.Why = core.Scrub(j.Why)
			jobs = append(jobs, j)
		}
	}
	q.Failed = jobs
	for i := range q.Errors {
		q.Errors[i].Text = core.Scrub(q.Errors[i].Text)
	}
	if q.Errors == nil {
		q.Errors = []QueueError{}
	}
	if q.Workers == nil {
		q.Workers = []string{}
	}
	core.WriteJSON(w, 200, q)
}

// QueueAct: POST /api/sites/{name}/queue {action: retry | forget, ids}. Empty ids = all of them. A job that runs again runs the project's own code.
func QueueAct(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok || !core.AppLogOK(w, ss) || !a.NotForCopy(w, name) {
		return
	}
	var in struct {
		Action string
		IDs    []string `json:"ids"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Action != "retry" && in.Action != "forget" {
		core.WriteError(w, 400, "aksi antrean: retry atau forget")
		return
	}
	if len(in.IDs) > queueMaxIDs {
		core.WriteError(w, 400, "id job tidak valid")
		return
	}
	for _, id := range in.IDs {
		if !jobIDRE.MatchString(id) {
			core.WriteError(w, 400, "id job tidak valid")
			return
		}
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	detail := name
	if len(in.IDs) > 0 {
		detail += " " + strconv.Itoa(len(in.IDs))
	}
	res := a.Mutate(append([]string{"laravel", "queue", in.Action, name}, in.IDs...), "")
	if in.Action == "retry" {
		a.Record(w, ss, a.ClientIP(r), "queue_retry", detail, res)
	} else {
		a.Record(w, ss, a.ClientIP(r), "queue_forget", detail, res)
	}
}
