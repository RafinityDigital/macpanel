package deploy

import (
	"net/http"
	"regexp"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// runRE: the id of a deploy, as cli/labcli/deployhist.py writes it.
var runRE = regexp.MustCompile(`^\d{8}-\d{6}(?:-\d+)?$`)

// History: the deploys of a site and which of them can still be taken back.
func History(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	res := a.RunLab([]string{"deploy", "history", name, "--json"}, "")
	var out map[string]any
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &out) {
		core.WriteError(w, 502, "gagal membaca riwayat deploy")
		return
	}
	core.WriteJSON(w, 200, out)
}

// Rollback takes a deploy back: its code and build output, or the copy of the database that was made before its migrations.
func Rollback(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok || !a.NotForCopy(w, name) {
		return
	}
	var in struct{ ID, What string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.What != "code" && in.What != "database" || !runRE.MatchString(in.ID) {
		core.WriteError(w, 400, "deploy yang dikembalikan tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	if in.What == "database" {
		core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "deploy_restore_db", name+" "+in.ID, core.OnlyDBs(ss, "deploy", "restore-db", name, in.ID), ""))
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "deploy_rollback", name+" "+in.ID, []string{"deploy", "rollback", name, in.ID}, ""))
}
