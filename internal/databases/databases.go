package databases

import (
	"encoding/json"
	"net/http"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// headerEngine recognizes the section headings of `lab db list`, with or without a version number ("MariaDB:", "MariaDB 11.8:", "PostgreSQL 17:"); versions are
// deliberately not hardcoded.
func headerEngine(t string) string {
	name := strings.TrimSuffix(t, ":")
	if i := strings.IndexByte(name, ' '); i > 0 {
		name = name[:i]
	}
	switch name {
	case "MariaDB":
		return "mariadb"
	case "MySQL":
		return "mysql"
	case "PostgreSQL":
		return "pgsql"
	}
	return ""
}

func ParseDBList(out string) map[string][]string {
	res := map[string][]string{"mariadb": {}, "mysql": {}, "pgsql": {}}
	cur := ""
	for _, ln := range strings.Split(out, "\n") {
		switch t := strings.TrimSpace(ln); {
		case strings.HasSuffix(t, ":") && headerEngine(t) != "":
			cur = headerEngine(t)
		case t != "" && t != "(kosong)" && cur != "" && core.DbRE.MatchString(t):
			res[cur] = append(res[cur], t)
		}
	}
	return res
}

// DBSizes reads the size (bytes) of every database from `lab db sizes`. A failed read does not break the page: the UI just does not show the sizes.
func DBSizes(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	res := a.RunLab([]string{"db", "sizes"}, "")
	if res.Code != 0 {
		core.WriteError(w, 502, "gagal membaca ukuran database")
		return
	}
	var sizes map[string]map[string]int64
	if err := json.Unmarshal([]byte(strings.TrimSpace(res.Out)), &sizes); err != nil {
		core.WriteError(w, 502, "gagal membaca ukuran database")
		return
	}
	out := map[string]map[string]int64{"mariadb": {}, "mysql": {}, "pgsql": {}}
	for eng, m := range sizes {
		if _, ok := out[eng]; !ok {
			continue
		}
		for n, v := range m {
			if core.DbRE.MatchString(n) && v >= 0 {
				out[eng][n] = v
			}
		}
	}
	core.WriteJSON(w, 200, map[string]any{"sizes": out})
}

func DBList(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	res := a.RunLab([]string{"db", "list"}, "")
	if res.Code != 0 {
		core.WriteError(w, 502, "gagal membaca daftar database")
		return
	}
	core.WriteJSON(w, 200, map[string]any{"databases": ParseDBList(res.Out), "system": []string{"dev"}})
}

// systemDBs are the databases/accounts of the server itself; the panel must not drop or dump them (lab refuses too).
var systemDBs = map[string]bool{"dev": true, "postgres": true, "template0": true, "template1": true, "mysql": true, "sys": true, "root": true, "admin": true, "information_schema": true, "performance_schema": true}

func ValidEngine(e string) bool { return e == "mariadb" || e == "mysql" || e == "pgsql" }

func dbParams(w http.ResponseWriter, r *http.Request) (engine, name string, ok bool) {
	engine, name = r.PathValue("engine"), r.PathValue("name")
	if !ValidEngine(engine) || !core.DbRE.MatchString(name) {
		core.WriteError(w, 400, "engine atau nama tidak valid")
		return "", "", false
	}
	if systemDBs[name] {
		core.WriteError(w, 400, "database sistem tidak boleh diubah dari panel")
		return "", "", false
	}
	return engine, name, true
}

func DBCreate(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Name, Engine, Env string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !ValidEngine(in.Engine) || !core.DbRE.MatchString(in.Name) {
		core.WriteError(w, 400, "engine atau nama tidak valid")
		return
	}
	args := []string{"db", "create", in.Name, "--engine", in.Engine}
	if in.Env != "" {
		p, err := a.ValidEnvFile(in.Env)
		if err != nil {
			core.WriteError(w, 400, err.Error())
			return
		}
		args = append(args, "--env", p)
	}
	a.Record(w, ss, a.ClientIP(r), "db_create", in.Engine+"/"+in.Name, a.Mutate(args, ""))
}

// mutateLong = Mutate with the time limit for long actions. A dump (also the one that is always made before a drop) grows with its data; past the limit for
// quick actions the process gets SIGKILL, so a large database could never be dumped or dropped from the panel.
func mutateLong(a *core.App, args []string, stdin string) core.Result {
	a.Mu.Lock()
	defer a.Mu.Unlock()
	defer a.MutGen.Add(1)
	return a.RunLabTimeout(args, stdin, a.LongTimeout)
}

func DBDump(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	engine, name, ok := dbParams(w, r)
	if !ok {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "db_dump", engine+"/"+name, mutateLong(a, []string{"db", "dump", name, "--engine", engine}, ""))
}

func DBDrop(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	engine, name, ok := dbParams(w, r)
	if !ok {
		return
	}
	var in struct{ Confirm string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Confirm != name {
		core.WriteError(w, 400, "ketik ulang nama database untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	// `lab db drop` asks for the name to be typed again on stdin; the confirmation by a person already happened above.
	a.Record(w, ss, a.ClientIP(r), "db_drop", engine+"/"+name, mutateLong(a, []string{"db", "drop", name, "--engine", engine}, name+"\n"))
}
