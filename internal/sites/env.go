package sites

import (
	"errors"
	"fmt"
	"html"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"sort"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

const MaxEnv = 64 << 10

// webDirs, projectMarks: served folders inside a project; "public" always is one, other names only when the folder above really is a project.
// Same as WEB_DIRS and MARKS in cli/labcli/siteroots.py (checked by cli/tests/test_go_contract.py).
var webDirs = []string{"public", "dist", "build", "out", "web", "public_html", "htdocs"}

var projectMarks = []string{".git", "composer.json", "package.json"}

// projectDir is the project folder of a served folder.
func projectDir(a *core.App, root string) string {
	base, up := filepath.Base(root), filepath.Dir(root)
	if base == "public" {
		return up
	}
	if www, err := filepath.EvalSymlinks(a.Wwwroot); err != nil || up == www || !slices.Contains(webDirs, base) {
		return root
	}
	for _, m := range projectMarks {
		if _, err := os.Stat(filepath.Join(up, m)); err == nil {
			return up
		}
	}
	return root
}

var errNoFolder = errors.New("situs ini tidak punya folder proyek yang dikenali")

// appMark: the file that `lab` leaves in the folder of a Go, Python, Next.js or Node project (META in cli/labcli/projects.py). nginx only forwards to such a
// project; its folder is wwwroot/<site> when its worker has no record of it (appRecord).
const appMark = ".macpanel.json"

// appRecord: the key in the definition of a worker that `macpanel site app` writes there (APP in cli/labcli/taskhist.py). The folder of such an app can have another
// name than its site. A file in the project cannot say this: it may come from somebody else's repository.
const appRecord = "LabApp"

var workDirRE = regexp.MustCompile(`<key>WorkingDirectory</key>\s*<string>([^<]*)</string>`)

const workerFile = "com.lab.worker."

var workerPlaces = []string{"Library/LaunchAgents", ".config/macminiops/disabled-tasks"}

// workerDir is the folder of the app behind a site, "" when the panel does not run one under that name. A worker that is turned off keeps its definition in the
// second place (DISABLED in cli/labcli/worker.py).
func workerDir(a *core.App, name string) string {
	for _, dir := range workerPlaces {
		b, err := os.ReadFile(filepath.Join(a.Home, dir, workerFile+name+".plist"))
		if err != nil {
			continue
		}
		if m := workDirRE.FindStringSubmatch(string(b)); m != nil && strings.Contains(string(b), "<key>"+appRecord+"</key>") {
			return html.UnescapeString(m[1])
		}
	}
	return ""
}

func envPath(a *core.App, name string) (string, error) {
	st, err := readSite(a, name)
	if err != nil {
		return "", errors.New("situs tidak ada")
	}
	if m := st.Info.Mode; m != "php" && m != "statis" && m != "apache" {
		served := workerDir(a, name)
		if served == "" {
			served = filepath.Join(a.Wwwroot, name)
			if fi, err := os.Lstat(filepath.Join(served, appMark)); err != nil || !fi.Mode().IsRegular() {
				return "", errNoFolder
			}
		}
		dir, err := a.UnderDev(served)
		if err != nil {
			return "", err
		}
		return filepath.Join(dir, ".env"), nil
	}
	root, err := a.UnderDev(st.Info.Target)
	if err != nil {
		return "", err
	}
	dir, err := a.UnderDev(projectDir(a, root))
	if err != nil {
		return "", errors.New("folder proyek harus di bawah ~/MacPanel/wwwroot")
	}
	return filepath.Join(dir, ".env"), nil
}

func EnvGet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	if ss.Role == "viewer" {
		core.WriteError(w, 403, "akun hanya-baca tidak bisa membuka ini. Minta admin, atau orang yang perannya boleh mengurusnya")
		return
	}
	p, err := envPath(a, name)
	if err != nil {
		core.WriteError(w, 400, err.Error())
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	fi, err := os.Lstat(p)
	if os.IsNotExist(err) {
		core.WriteJSON(w, 200, map[string]any{"exists": false, "content": "", "path": filepath.Base(filepath.Dir(p)) + "/.env"})
		return
	}
	if err != nil || !fi.Mode().IsRegular() || fi.Size() > MaxEnv {
		core.WriteError(w, 400, ".env bukan berkas biasa atau lebih dari 64 KB")
		return
	}
	b, _ := os.ReadFile(p)
	a.Store.Audit(ss.User, "env_read", name, a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"exists": true, "content": string(b), "path": filepath.Base(filepath.Dir(p)) + "/.env"})
}

func EnvSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct{ Content string }
	if !core.DecodeJSONLimit(w, r, &in, 2*MaxEnv+1024) {
		return
	}
	if len(in.Content) > MaxEnv || strings.ContainsRune(in.Content, 0) {
		core.WriteError(w, 400, "isi .env maksimal 64 KB tanpa karakter NUL")
		return
	}
	p, err := envPath(a, name)
	if err != nil {
		core.WriteError(w, 400, err.Error())
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	if !a.LockOr409(w) {
		return
	}
	defer a.Mu.Unlock()
	if fi, err := os.Lstat(p); err == nil {
		if !fi.Mode().IsRegular() {
			core.WriteError(w, 400, ".env bukan berkas biasa")
			return
		}
		old, _ := os.ReadFile(p)
		bak := p + ".bak." + a.Now().Format("20060102-150405")
		if err := os.WriteFile(bak, old, 0o600); err != nil {
			core.WriteError(w, 500, "gagal membuat cadangan")
			return
		}
		baks, _ := filepath.Glob(p + ".bak.*")
		sort.Strings(baks)
		for len(baks) > 3 {
			_ = os.Remove(baks[0])
			baks = baks[1:]
		}
	}
	tmp := p + ".tmp"
	if err := os.WriteFile(tmp, []byte(in.Content), 0o600); err != nil {
		core.WriteError(w, 500, "gagal menulis")
		return
	}
	if err := os.Rename(tmp, p); err != nil {
		_ = os.Remove(tmp)
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	a.Store.Audit(ss.User, "env_write", name+" ("+fmt.Sprint(len(in.Content))+" byte)", a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"saved": true})
}
