package jobs

import (
	"net/http"
	"slices"
	"strconv"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

func Jobs(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	p, ok := core.PageParams(w, r)
	if !ok {
		return
	}
	pg, err := a.Store.JobsPage(p)
	if err != nil {
		core.WriteError(w, 500, "gagal membaca riwayat pekerjaan")
		return
	}
	// "jobs" stays for old clients; "rows", "next" and "total" are the new pagination contract
	core.WriteJSON(w, 200, map[string]any{"jobs": pg.Rows, "rows": pg.Rows, "next": pg.Next, "total": pg.Total})
}

func Job(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id < 1 {
		core.WriteError(w, 400, "id tidak valid")
		return
	}
	j := a.Store.GetJob(id)
	if j == nil || !core.SeesJob(ss, j.User) {
		core.WriteError(w, 404, "pekerjaan tidak ada")
		return
	}
	core.WriteJSON(w, 200, j)
}

// Active: the jobs that are queued or running, for the process tray and for picking up monitoring again after a page reload.
func Active(a *core.App, w http.ResponseWriter, _ *http.Request, ss *store.Session) {
	rows := slices.DeleteFunc(a.Store.ActiveJobs(), func(j store.JobRow) bool { return !core.SeesJob(ss, j.User) })
	if rows == nil {
		rows = []store.JobRow{}
	}
	core.WriteJSON(w, 200, map[string]any{"jobs": rows, "now": a.Now().Unix()})
}

// Delete removes the history entry of one finished job (admin + step-up). A queued or running job is refused.
func Delete(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id < 1 {
		core.WriteError(w, 400, "id tidak valid")
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	j := a.Store.GetJob(id)
	if j == nil {
		core.WriteError(w, 404, "pekerjaan tidak ada")
		return
	}
	if j.Status == store.JobRunning || j.Status == store.JobQueued {
		core.WriteError(w, 409, "pekerjaan masih "+j.Status+"; tunggu sampai selesai")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	ok, err := a.Store.DeleteJob(id)
	if err != nil {
		core.WriteError(w, 500, "gagal menghapus pekerjaan")
		return
	}
	if !ok {
		core.WriteError(w, 409, "pekerjaan sedang berjalan atau sudah dihapus")
		return
	}
	a.Store.Audit(ss.User, "job_delete", "#"+strconv.FormatInt(id, 10)+" "+j.Action+" ("+j.Status+")", a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"deleted": 1})
}

// DeleteMany removes many job history entries: scope "failed" (failed/timeout/interrupted) or "done" (everything that has finished).
func DeleteMany(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Scope string `json:"scope"`
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if in.Scope != "failed" && in.Scope != "done" {
		core.WriteError(w, 400, "scope harus failed atau done")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	n, err := a.Store.DeleteJobs(in.Scope)
	if err != nil {
		core.WriteError(w, 500, "gagal menghapus riwayat pekerjaan")
		return
	}
	a.Store.Audit(ss.User, "job_delete_many", in.Scope+": "+strconv.FormatInt(n, 10)+" job", a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"deleted": n})
}
