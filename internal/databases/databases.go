package databases

import (
	"encoding/json"
	"net/http"
	"slices"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// DBSizes reads the size (bytes) of every database from `macpanel db sizes`. A failed read does not break the page: the UI just does not show the sizes.
func DBSizes(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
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
			if core.DbRE.MatchString(n) && v >= 0 && core.SeesDB(ss, eng, n) {
				out[eng][n] = v
			}
		}
	}
	core.WriteJSON(w, 200, map[string]any{"sizes": out})
}

func DBList(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	res := a.RunLab([]string{"db", "list"}, "")
	if res.Code != 0 {
		core.WriteError(w, 502, "gagal membaca daftar database")
		return
	}
	dbs := core.ParseDBList(res.Out)
	for eng, names := range dbs {
		dbs[eng] = slices.DeleteFunc(names, func(n string) bool { return !core.SeesDB(ss, eng, n) })
	}
	core.WriteJSON(w, 200, map[string]any{"databases": dbs, "system": []string{"dev"}})
}

func ValidEngine(e string) bool { return e == "mariadb" || e == "mysql" || e == "pgsql" }

func dbParams(w http.ResponseWriter, r *http.Request) (engine, name string, ok bool) {
	engine, name = r.PathValue("engine"), r.PathValue("name")
	if !ValidEngine(engine) || !core.DbRE.MatchString(name) {
		core.WriteError(w, 400, "engine atau nama tidak valid")
		return "", "", false
	}
	if core.SystemDBs[name] {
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
	// `macpanel db drop` asks for the name to be typed again on stdin; the confirmation by a person already happened above.
	res := mutateLong(a, []string{"db", "drop", name, "--engine", engine}, name+"\n")
	if res.Code == 0 {
		a.Store.ForgetDBAccess(engine, name)
	}
	a.Record(w, ss, a.ClientIP(r), "db_drop", engine+"/"+name, res)
}
