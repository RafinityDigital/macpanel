package sites

import (
	"encoding/json"
	"errors"
	"maps"
	"net/http"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// An existing Go, Next.js, Node or Python project becomes a site: `macpanel site app-check` says what it is, `macpanel site app` installs it.

// appKinds: the projects that run as a process of their own, as `macpanel site app` knows them.
var appKinds = map[string]bool{"go": true, "python": true, "nextjs": true, "node": true}

var appDB = map[string]bool{"": true, "mariadb": true, "mysql": true, "pgsql": true}

// AppCheck is what `macpanel site app-check --json` answers.
type AppCheck struct {
	OK        bool     `json:"ok"`
	Why       string   `json:"why"`
	Text      string   `json:"text"`
	Kind      string   `json:"kind"`
	Framework string   `json:"framework"`
	Runtime   string   `json:"runtime"`
	Versions  []string `json:"versions"`
	Build     string   `json:"build"`
	Run       string   `json:"run"`
	Targets   []string `json:"targets"`
	Lock      string   `json:"lock"`
	Env       struct {
		Exists  bool     `json:"exists"`
		Example string   `json:"example"`
		Keys    []AppKey `json:"keys"`
		Missing []string `json:"missing"`
	} `json:"env"`
	DB struct {
		Suggest string   `json:"suggest"`
		Keys    []string `json:"keys"`
	} `json:"db"`
	Warn []string `json:"warn"`
}

// AppKey is one setting from the example file of the project; its value comes from that file, never from .env.
type AppKey struct {
	Key    string `json:"key"`
	Value  string `json:"value"`
	Secret bool   `json:"secret"`
	Make   bool   `json:"make"`
}

// appFolder turns a folder ("toko", "org/api", or a full path) into its real path relative to wwwroot, the only form that `macpanel site app` takes.
func appFolder(a *core.App, folder string) (string, error) {
	if folder == "" {
		return "", errors.New("folder tidak ada")
	}
	if !strings.HasPrefix(folder, "/") && !strings.HasPrefix(folder, "~/") {
		folder = a.Wwwroot + "/" + folder
	}
	dir, err := a.ValidTarget(folder)
	if err != nil {
		return "", err
	}
	root, err := filepath.EvalSymlinks(a.Wwwroot)
	if err != nil {
		return "", errors.New("folder tidak ada")
	}
	rel, err := filepath.Rel(root, dir)
	if err != nil || strings.HasPrefix(rel, "-") { // it would be read as an option
		return "", errors.New("nama folder tidak boleh diawali tanda hubung")
	}
	return rel, nil
}

// AppCheckGet reads the folder and runs nothing from it. The values are shown in a form and written to .env from there, so they are not masked: a masked value
// would be saved over the real one. That is why it is closed to read-only accounts and to tokens below "full".
func AppCheckGet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AppLogOK(w, ss) {
		return
	}
	folder, err := appFolder(a, r.URL.Query().Get("folder"))
	if err != nil {
		core.WriteError(w, 400, err.Error())
		return
	}
	var l core.Lenient[AppCheck]
	reason, ok := a.LabData([]string{"site", "app-check", folder, "--json"}, 60*time.Second, &l)
	if !ok {
		if msg := labWhy(reason); msg != "" {
			core.WriteError(w, 502, msg)
			return
		}
		core.WriteError(w, 502, "gagal memeriksa isi folder ini")
		return
	}
	out := l.V
	for _, list := range []*[]string{&out.Versions, &out.Targets, &out.Env.Missing, &out.DB.Keys, &out.Warn} {
		if *list == nil {
			*list = []string{}
		}
	}
	if out.Env.Keys == nil {
		out.Env.Keys = []AppKey{}
	}
	core.WriteJSON(w, 200, out)
}

// appReq is the form of the step "Siapkan aplikasi"; everything after Folder goes to `macpanel site app` through stdin.
type appReq struct {
	Name    string            `json:"name"`
	Folder  string            `json:"folder"`
	Kind    string            `json:"kind"`
	Runtime string            `json:"runtime"`
	Build   string            `json:"build"`
	Run     string            `json:"run"`
	Target  string            `json:"target"`
	Port    int               `json:"port"`
	Env     map[string]string `json:"env"`
	DB      string            `json:"db"`
}

var appTargetRE = regexp.MustCompile(`^\.(/[A-Za-z0-9_][A-Za-z0-9._-]{0,99}){0,8}$`)

// appEnvKeyRE: same as KEY in cli/labcli/appsetup.py. The names come from the example file of the project, and some have a dot.
var appEnvKeyRE = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_.]{0,99}$`)

const maxAppKeys = 500

// shellSigns: a command is split into words and run without a shell, so these would reach the program as plain text. Same as JOINED in
// cli/labcli/appdetect.py and in ui/src/features/sites/appCheck.ts.
var shellSigns = regexp.MustCompile("[|;&<>`$\n]")

// badApp is the reason why a request cannot be right; "" = pass it on. It never repeats a value: a secret may have been typed in the wrong field.
func badApp(in appReq) string {
	switch {
	case !newNameOK(in.Name):
		return "nama: huruf kecil, angka, tanda hubung (maks 30), bukan nama sistem"
	case !appNameRE.MatchString(in.Name):
		return "nama proyek aplikasi diawali huruf"
	case !appKinds[in.Kind]:
		return "jenis: go, python, nextjs, atau node"
	case in.Runtime != "" && !runtimeRE.MatchString(in.Runtime):
		return "versi runtime: mis. 24 atau 24.22.3"
	case !appPortOK(in.Port):
		return "port 1024-65535, bukan port sistem"
	case !appDB[in.DB]:
		return "database: mariadb, mysql, atau pgsql"
	case in.Target != "" && (in.Kind != "go" || !appTargetRE.MatchString(in.Target)):
		return "folder paket main tidak valid; tulis seperti ./cmd/api"
	case strings.TrimSpace(in.Run) == "":
		return "perintah menjalankan wajib diisi"
	}
	for _, cmd := range []string{in.Build, in.Run} {
		if len(cmd) > 500 || strings.ContainsFunc(cmd, func(c rune) bool { return c < ' ' || c == 0x7f }) {
			return "perintah: satu baris, maksimal 500 karakter"
		}
		if shellSigns.MatchString(cmd) {
			return "perintah dengan &, |, ;, <, >, $, atau ` tidak bisa dipakai karena dijalankan tanpa shell; tulis sebagai skrip di package.json lalu jalankan skrip itu"
		}
	}
	size := 0
	for k, v := range in.Env {
		size += len(k) + len(v) + 2
		if !appEnvKeyRE.MatchString(k) {
			return "nama kunci .env hanya huruf, angka, titik, dan garis bawah"
		}
		if strings.ContainsRune(v, 0) {
			return "isi .env maksimal 64 KB tanpa karakter NUL"
		}
	}
	if size > MaxEnv || len(in.Env) > maxAppKeys {
		return "isi .env maksimal 64 KB tanpa karakter NUL"
	}
	return ""
}

// AppInstall runs the code of the project (packages, build, the app itself), so it asks for the password again, like a deploy.
func AppInstall(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in appReq
	if !core.DecodeJSONLimit(w, r, &in, 2*MaxEnv+4096) {
		return
	}
	if why := badApp(in); why != "" {
		core.WriteError(w, 400, why)
		return
	}
	folder, err := appFolder(a, in.Folder)
	if err != nil {
		core.WriteError(w, 400, err.Error())
		return
	}
	if !a.NameFree(w, in.Name) || !a.RequireStepUp(w, ss) {
		return
	}
	if in.Env == nil {
		in.Env = map[string]string{}
	}
	stdin, err := json.Marshal(map[string]any{"kind": in.Kind, "runtime": in.Runtime, "build": strings.TrimSpace(in.Build), "run": strings.TrimSpace(in.Run), "target": in.Target, "port": in.Port, "env": in.Env, "db": in.DB})
	if err != nil {
		core.WriteError(w, 400, "isi .env maksimal 64 KB tanpa karakter NUL")
		return
	}
	detail := in.Name
	if folder != in.Name {
		detail += " <- " + folder
	}
	forget(a, in.Name)
	core.RespondAsync(w, a.StartAsyncHiding(ss, a.ClientIP(r), "site_app", detail, []string{"site", "app", in.Name, "--folder", folder}, string(stdin)+"\n", envToHide(in.Env, in.Name+"."+a.TLD)))
}

func appPortOK(p int) bool {
	return p == 0 || p >= 1024 && p <= 65535 && !core.BlockedPorts[p] && p != 9101
}

// secretName: names of settings whose value is a secret however short or plain it looks.
var secretName = regexp.MustCompile(`(?i)secret|token|pass|pwd|key|salt|credential|private|auth|dsn`)

// plainValue: words and numbers that say nothing by themselves ("production", "3000", "127.0.0.1"). Masking them would only make the log unreadable.
var plainValue = regexp.MustCompile(`^(?:[a-z]+|[0-9.:]+)$`)

// envToHide: what a build or an app may print of its own settings, and what must not end up in the job history. host is the address of the site itself, which
// the last line of the output names.
func envToHide(env map[string]string, host string) []string {
	var out []string
	for _, k := range slices.Sorted(maps.Keys(env)) {
		secret := secretName.MatchString(k)
		for ln := range strings.SplitSeq(env[k], "\n") { // a private key is printed line by line
			v := strings.TrimSpace(ln)
			switch {
			case len(v) < 4, strings.Contains(host, v):
			case secret:
				out = append(out, v)
			case len(v) < 6, plainValue.MatchString(v), strings.Contains(v, host), strings.Contains(v, "localhost"), strings.Contains(v, "127.0.0.1"):
			default:
				out = append(out, v)
			}
		}
	}
	return out
}
