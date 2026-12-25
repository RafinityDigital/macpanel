package backup

import (
	"net/http"
	"regexp"
	"slices"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Restore from a backup. The private age key goes only through the request body and then the stdin of `lab`: it never becomes an argument, part of a job, or
// part of the audit trail.

// restoreLimit: several sites in a row (packages, build, database) can go far beyond the normal limit for long actions.
const restoreLimit = 3 * time.Hour

var (
	rsKeyRE  = regexp.MustCompile(`^AGE-SECRET-KEY-(PQ-)?1[0-9A-Z]{40,1000}$`) // 1000 = the repetition limit of Go regexp
	rsSiteRE = regexp.MustCompile(`^(folder:[A-Za-z0-9][A-Za-z0-9._ -]{0,79}|[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?)$`)
	rsDBRE   = regexp.MustCompile(`^(mariadb|mysql|pgsql):[a-z][a-z0-9_]{0,31}$`)
	rsTaskRE = regexp.MustCompile(`^com\.lab\.(worker|job)\.[a-z][a-z0-9-]{0,45}$`)
	rsKeptRE = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{0,39}\.\d{8}-\d{6}$`)
)

const rsMax = 200

type restoreRef struct{ Loc, Name, Key, Lang string }

// restoreKey takes the key line from the pasted text (the whole content of an age-keygen file is fine). The error does not contain that text.
func restoreKey(w http.ResponseWriter, s string) (string, bool) {
	var keep []string
	for _, l := range strings.Split(s, "\n") {
		l = strings.TrimSpace(l)
		if l == "" || strings.HasPrefix(l, "#") {
			continue
		}
		if !rsKeyRE.MatchString(l) || len(keep) == 10 {
			core.WriteError(w, 400, "kunci tidak dikenali: kunci privat age diawali AGE-SECRET-KEY-")
			return "", false
		}
		keep = append(keep, l)
	}
	if len(keep) == 0 {
		return "", true
	}
	return strings.Join(keep, "\n") + "\n", true
}

func rsLang(l string) string {
	if l == "en" {
		return "en"
	}
	return "id"
}

func (in restoreRef) args(w http.ResponseWriter, act string) ([]string, bool) {
	if !bkLocOK(in.Loc) || !bkNameRE.MatchString(in.Name) {
		core.WriteError(w, 400, "lokasi atau nama backup tidak valid")
		return nil, false
	}
	return []string{"restore", act, in.Name, "--loc", in.Loc, "--lang", rsLang(in.Lang)}, true
}

// RestoreList: the backups on all known disks (available: false while their disk is not mounted) and the last restore.
func RestoreList(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"restore", "list"}, 60*time.Second, "gagal membaca daftar backup")
}

// RestoreShow: the content of a backup that has been checked, its state on this Mac, and the result per item (also used to follow the progress).
func RestoreShow(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	q := r.URL.Query()
	args, ok := restoreRef{Loc: q.Get("loc"), Name: q.Get("name"), Lang: q.Get("lang")}.args(w, "show")
	if !ok {
		return
	}
	res := a.RunLabTimeout(args, "", 60*time.Second)
	var raw map[string]any
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &raw) {
		if msg := strings.TrimPrefix(strings.TrimSpace(res.Out), "lab: "); res.Code == 1 && msg != "" && !strings.Contains(msg, "\n") && len(msg) < 400 {
			core.WriteError(w, 422, msg)
			return
		}
		core.WriteError(w, 502, "gagal membaca isi backup")
		return
	}
	core.WriteJSON(w, 200, raw)
}

// RestoreCheck checks the integrity of the backup and reads its content. It only reads the backup, but it can receive a private key, so it still asks for the
// password again.
func RestoreCheck(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in restoreRef
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	args, ok := in.args(w, "check")
	if !ok {
		return
	}
	key, ok := restoreKey(w, in.Key)
	if !ok || !a.RequireStepUp(w, ss) {
		return
	}
	if key != "" {
		args = append(args, "--key-stdin")
	}
	core.RespondAsync(w, a.StartAsyncLimit(ss, a.ClientIP(r), "restore_check", in.Name, args, key, restoreLimit)) // checksums a whole backup on a slow USB disk
}

func pickList(w http.ResponseWriter, items []string, re *regexp.Regexp) (string, bool) {
	if len(items) > rsMax {
		core.WriteError(w, 400, "pilihan pemulihan tidak valid")
		return "", false
	}
	for _, i := range items {
		if !re.MatchString(i) {
			core.WriteError(w, 400, "pilihan pemulihan tidak valid")
			return "", false
		}
	}
	return strings.Join(items, ","), true
}

// RestoreRun restores the selected items. What is already on this Mac is only replaced when it is also named in replace, and lab keeps the current version
// first; `lab restore apply` checks everything again.
func RestoreRun(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		restoreRef
		Sites, Dbs, Tasks, Replace []string
		Pairs                      map[string]string
		Build                      bool
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	args, ok := in.args(w, "apply")
	if !ok {
		return
	}
	n := 0
	for _, p := range []struct {
		flag  string
		items []string
		re    *regexp.Regexp
	}{{"--sites", in.Sites, rsSiteRE}, {"--dbs", in.Dbs, rsDBRE}, {"--tasks", in.Tasks, rsTaskRE}} {
		v, ok := pickList(w, p.items, p.re)
		if !ok {
			return
		}
		if v != "" {
			args = append(args, p.flag, v)
			n += len(p.items)
		}
	}
	if n == 0 {
		core.WriteError(w, 400, "pilih minimal satu yang dipulihkan")
		return
	}
	for _, i := range in.Replace {
		if !slices.Contains(in.Sites, i) && !slices.Contains(in.Dbs, i) { // both lists were checked above
			core.WriteError(w, 400, "pilihan pemulihan tidak valid")
			return
		}
	}
	if len(in.Replace) > 0 {
		args = append(args, "--replace", strings.Join(in.Replace, ","))
	}
	for db, site := range in.Pairs {
		if !rsDBRE.MatchString(db) || (site != "" && !rsSiteRE.MatchString(site)) || len(in.Pairs) > rsMax {
			core.WriteError(w, 400, "pilihan pemulihan tidak valid")
			return
		}
		args = append(args, "--pair", db+"="+site)
	}
	if !in.Build {
		args = append(args, "--no-build")
	}
	key, ok := restoreKey(w, in.Key)
	if !ok || !a.RequireStepUp(w, ss) {
		return
	}
	if key != "" {
		args = append(args, "--key-stdin")
	}
	args = append(args, "--yes")
	core.RespondAsync(w, a.StartAsyncLimit(ss, a.ClientIP(r), "restore_run", in.Name, args, key, restoreLimit))
}

// RestoreKept: POST /api/restore/kept {id, action}. "undo" swaps a kept version with the one in use, which is then kept in its place; "forget" deletes it.
func RestoreKept(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ ID, Action, Lang string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !rsKeptRE.MatchString(in.ID) || (in.Action != "undo" && in.Action != "forget") {
		core.WriteError(w, 400, "pilihan pemulihan tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsyncLimit(ss, a.ClientIP(r), "restore_"+in.Action, in.ID, []string{"restore", in.Action, in.ID, "--lang", rsLang(in.Lang)}, "", restoreLimit))
}
