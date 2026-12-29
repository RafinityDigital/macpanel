package databases

import (
	"net/http"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// engineName is the name people read in the history and the job list.
var engineName = map[string]string{"mariadb": "MariaDB", "mysql": "MySQL", "pgsql": "PostgreSQL"}

// DBInstall: POST /api/db/{engine}/install. Installs a missing engine, creates its root password, and runs it on loopback (`macpanel setup db`).
// Existing data is never overwritten; running it again after a failure continues from there.
func DBInstall(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	engine := r.PathValue("engine")
	if !ValidEngine(engine) {
		core.WriteError(w, 400, "mesin database tidak dikenal")
		return
	}
	var in struct {
		Lang string `json:"lang"`
	}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	lang := "id"
	if in.Lang == "en" {
		lang = "en"
	}
	core.RespondAsync(w, a.StartAsyncLimit(ss, a.ClientIP(r), "db_install", engineName[engine], []string{"setup", "db", engine, "--lang", lang}, "", core.InstallLimit))
}
