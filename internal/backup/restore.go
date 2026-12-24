package backup

import (
	"net/http"
	"regexp"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Pemulihan dari backup. Kunci privat age hanya lewat badan permintaan lalu stdin `lab`: tidak pernah menjadi argumen, isi job, atau audit.

// restoreLimit: beberapa situs berturut-turut (paket, build, database) bisa jauh melewati batas aksi panjang biasa.
const restoreLimit = 3 * time.Hour

var (
	rsKeyRE  = regexp.MustCompile(`^AGE-SECRET-KEY-(PQ-)?1[0-9A-Z]{40,1000}$`) // 1000 = batas pengulangan regexp Go
	rsSiteRE = regexp.MustCompile(`^(folder:[A-Za-z0-9][A-Za-z0-9._ -]{0,79}|[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?)$`)
	rsDBRE   = regexp.MustCompile(`^(mariadb|mysql|pgsql):[a-z][a-z0-9_]{0,31}$`)
	rsTaskRE = regexp.MustCompile(`^com\.lab\.(worker|job)\.[a-z][a-z0-9-]{0,45}$`)
)

const rsMax = 200

type restoreRef struct{ Loc, Name, Key, Lang string }

// restoreKey mengambil baris kunci dari teks yang ditempel (isi berkas age-keygen boleh utuh). Galat tidak memuat isinya.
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

// RestoreList: backup di semua disk yang terpasang, disk yang tidak terpasang, dan pemulihan terakhir.
func RestoreList(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"restore", "list"}, 60*time.Second, "gagal membaca daftar backup")
}

// RestoreShow: isi backup yang sudah diperiksa, keadaannya di Mac ini, dan hasil per item (dipakai juga untuk memantau).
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

// RestoreCheck memeriksa keutuhan backup dan membaca isinya. Hanya membaca backup, tetapi bisa menerima kunci privat, jadi tetap meminta kata sandi ulang.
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
	core.RespondAsync(w, a.StartAsyncLimit(ss, a.ClientIP(r), "restore_check", in.Name, args, key, restoreLimit)) // checksum seluruh backup dari disk USB yang lambat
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

// RestoreRun memulihkan item yang dipilih. Yang sudah ada tidak pernah ditimpa; `lab restore apply` memeriksa ulang semuanya.
func RestoreRun(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		restoreRef
		Sites, Dbs, Tasks []string
		Pairs             map[string]string
		Build             bool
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
