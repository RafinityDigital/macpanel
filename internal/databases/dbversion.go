package databases

import (
	"encoding/json"
	"net/http"
	"regexp"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Database version: PostgreSQL "18", MySQL/MariaDB "9.7" or "10.11". This value ends up in the arguments of lab, so its format is strictly limited.
var dbVerRE = regexp.MustCompile(`^[0-9]{1,2}(\.[0-9]{1,2})?$`)

var formulaOf = map[string]string{"pgsql": "postgresql", "mysql": "mysql", "mariadb": "mariadb"}

// DBVersion returns the name of the Homebrew formula for (engine, version), e.g. postgresql@18. Also used as the word to type for confirmation.
func DBVersion(engine, version string) (string, bool) {
	f, ok := formulaOf[engine]
	if !ok || !dbVerRE.MatchString(version) {
		return "", false
	}
	return f + "@" + version, true
}

type dbVersionRow struct {
	Version   string `json:"version"`
	Installed bool   `json:"installed"`
	Active    bool   `json:"active"`
	Newer     bool   `json:"newer"`
	Formula   string `json:"formula"`
}

type dbVersions struct {
	Engine   string         `json:"engine"`
	Label    string         `json:"label"`
	Active   string         `json:"active"`
	Versions []dbVersionRow `json:"versions"`
	Note     string         `json:"note"`
}

// ParseDBVersions reads the output of `macpanel db versions` and drops everything with an invalid format (values from lab are limited again on the panel side).
func ParseDBVersions(engine, out string) (dbVersions, bool) {
	var in dbVersions
	if json.Unmarshal([]byte(out), &in) != nil || in.Engine != engine || !dbVerRE.MatchString(in.Active) {
		return dbVersions{}, false
	}
	res := dbVersions{Engine: engine, Label: in.Label, Active: in.Active, Versions: []dbVersionRow{}}
	if len(in.Label) > 40 {
		res.Label = ""
	}
	if len(in.Note) <= 200 {
		res.Note = in.Note
	}
	for _, v := range in.Versions {
		f, ok := DBVersion(engine, v.Version)
		if !ok || v.Formula != f {
			continue
		}
		res.Versions = append(res.Versions, v)
	}
	return res, true
}

// DBVersionList: GET /api/db/{engine}/versions. Read-only.
func DBVersionList(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	engine := r.PathValue("engine")
	if !ValidEngine(engine) {
		core.WriteError(w, 400, "mesin database tidak dikenal")
		return
	}
	res := a.RunLab([]string{"db", "versions", engine}, "")
	if res.Code != 0 {
		core.WriteError(w, 502, "gagal membaca daftar versi")
		return
	}
	v, ok := ParseDBVersions(engine, res.Out)
	if !ok {
		core.WriteError(w, 502, "keluaran daftar versi tidak dikenali")
		return
	}
	core.WriteJSON(w, 200, v)
}

// DBUpgrade: POST /api/db/{engine}/upgrade {version, mode, confirm}. mode "rehearse" = install + rehearse, then stop; "switch" = install + rehearse + switch.
// Always needs step-up and the name of the target formula typed again.
func DBUpgrade(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	engine := r.PathValue("engine")
	if !ValidEngine(engine) {
		core.WriteError(w, 400, "mesin database tidak dikenal")
		return
	}
	var in struct {
		Version string `json:"version"`
		Mode    string `json:"mode"`
		Confirm string `json:"confirm"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	formula, ok := DBVersion(engine, in.Version)
	if !ok {
		core.WriteError(w, 400, "versi tidak valid")
		return
	}
	if in.Mode != "rehearse" && in.Mode != "switch" {
		core.WriteError(w, 400, "mode harus rehearse atau switch")
		return
	}
	if in.Confirm != formula {
		core.WriteError(w, 400, "ketik ulang nama formula tujuan untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"db", "upgrade", engine, in.Version, "--yes"}
	if in.Mode == "rehearse" {
		args = append(args, "--rehearse-only")
	}
	core.RespondAsync(w, a.StartAsyncLimit(ss, a.ClientIP(r), "db_upgrade", engine+"/"+formula+"/"+in.Mode, args, "", core.CutoverLimit))
}
