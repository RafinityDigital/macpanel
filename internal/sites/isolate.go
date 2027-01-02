package sites

import (
	"errors"
	"html"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"
	"unicode"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Isolation of a site (`macpanel isolate`). The CLI builds the box, moves the site into it and puts everything back when that fails. The panel shows the state and
// what was refused, passes on what the owner decides, and keeps its own changes to the nginx config from taking the site out of its box.

const (
	boxRead   = 30 * time.Second
	boxDenied = 60 * time.Second // reads the log of macOS: a few seconds for an hour of it
	maxPlace  = 1024             // the longest path of macOS
)

var errBoxRecord = errors.New("catatan isolasi tidak terbaca (server/isolate/isolate.json), jadi tidak ada yang diubah")

var errBoxPHP = errors.New("PHP situs ini tidak berjalan dengan config baru, config lama dipulihkan:")

// ---------- the nginx config of an isolated site ----------

const sharedSockets = "/opt/homebrew/var/run/"

// phpSocket: the PHP that runs this site. The name of the file is the same for both, so that the PHP version can always be read from it.
func phpSocket(name, version string, boxed bool) string {
	dir := sharedSockets
	if boxed {
		dir = core.BoxSockets + name + "/"
	}
	return dir + "php-fpm-dev-" + version + ".sock"
}

// usesBox: this config sends the site to the PHP in its own box.
func usesBox(name, conf string) bool { return strings.Contains(conf, core.BoxSockets+name+"/") }

// linksFile: nginx runs outside the box, so for these sites it follows no link in their folder. `macpanel nginx reload` writes this file and the line that includes it
// (cli/labcli/nginxlinks.py); the panel only keeps the line where it belongs.
func linksFile(a *core.App, name string) string { return a.NginxDir + "/links/" + name + ".conf" }

func linksLine(a *core.App, name string) string { return "    include " + linksFile(a, name) + ";\n" }

// unboxed is the config as it would be without the isolation and without a format for the log, to tell what was edited by hand from what MacPanel put there.
func unboxed(a *core.App, name, conf string) string {
	conf = strings.ReplaceAll(conf, ".log "+siteLog+";", ".log;")
	return strings.ReplaceAll(strings.ReplaceAll(conf, linksLine(a, name), ""), "unix:"+core.BoxSockets+name+"/", "unix:"+sharedSockets)
}

func isBoxed(a *core.App, name string) (bool, error) {
	all, known := a.Isolated()
	if !known {
		return false, errBoxRecord
	}
	_, yes := all[name]
	return yes, nil
}

// The same patterns as in cli/labcli/isolaterun.py and nginxlinks.py.
var (
	fastcgiSock = regexp.MustCompile(`(\bfastcgi_pass\s+unix:)\S*/php-fpm-dev-([0-9]\.[0-9]{1,2})\.sock`)
	linksRE     = regexp.MustCompile(`(?m)^[ \t]*include [^;\n]*/nginx/links/[^;\n]*;\n`)
	serverRE    = regexp.MustCompile(`(?m)^([ \t]*server[ \t]*\{)\n?`)
)

// toBox makes an older version of a config fit the site as it is now: with the PHP and the line of its box, or without them. Otherwise restoring a version from
// before the isolation would take the site out of its box, and the other way around would leave it without PHP.
func toBox(a *core.App, name, conf string) string {
	boxed, err := isBoxed(a, name)
	if err != nil {
		return conf // CheckConf says so
	}
	conf = fastcgiSock.ReplaceAllStringFunc(linksRE.ReplaceAllString(conf, ""), func(s string) string {
		m := fastcgiSock.FindStringSubmatch(s)
		return m[1] + phpSocket(name, m[2], boxed)
	})
	if !boxed {
		return conf
	}
	return serverRE.ReplaceAllStringFunc(conf, func(s string) string { return strings.TrimSuffix(s, "\n") + "\n" + linksLine(a, name) })
}

// sameBox: the box was made for one kind of site, one project folder and one port. The CLI refuses to start the site with others, so it would stay down.
func sameBox(a *core.App, was, now SiteInfo) bool {
	project := func(s SiteInfo) string {
		if real, err := a.UnderDev(s.Target); err == nil {
			return projectDir(a, real)
		}
		return s.Target // a port, or a folder that is gone
	}
	return was.Mode == now.Mode && project(was) == project(now)
}

// ---------- the state ----------

type boxAllowed struct {
	Kind string `json:"kind"`
	What string `json:"what"`
	At   int64  `json:"at"`
}

// BoxState is one site in the answer of `macpanel isolate status`.
type BoxState struct {
	State      string       `json:"state"` // off, on, trial, failed, busy while a command starts it again, or none: this site has no box (why); unknown when the record is damaged
	Why        string       `json:"why"`
	Since      int64        `json:"since"`
	TrialUntil int64        `json:"trial_until"`
	Allow      []boxAllowed `json:"allow"`
	Error      string       `json:"error"`
}

// BoxStates is what `macpanel isolate status` says; no names = every site. known is false when its record is damaged.
func BoxStates(a *core.App, name ...string) (states map[string]BoxState, known, ok bool) {
	var d struct {
		Damaged bool                `json:"damaged"`
		Sites   map[string]BoxState `json:"sites"`
	}
	if _, ok := a.LabData(append([]string{"isolate", "status", "--json"}, name...), boxRead, &d); !ok {
		return nil, false, false
	}
	for n, s := range d.Sites {
		s.Error = store.Clean(core.Scrub(s.Error), 400)
		s.Allow = slices.DeleteFunc(append([]boxAllowed{}, s.Allow...), func(x boxAllowed) bool { return !placeOK(x.Kind, x.What) })
		d.Sites[n] = s
	}
	return d.Sites, !d.Damaged, true
}

type boxRefusal struct {
	Program string   `json:"program"`
	Op      string   `json:"op"`
	What    string   `json:"what"`
	Times   int64    `json:"times"`
	Trial   bool     `json:"trial"` // only written down, because the site was on trial
	Never   bool     `json:"never"` // nobody can allow this
	Offer   []string `json:"offer"` // [kind, folder or port] that the owner could allow; null = nothing
	First   int64    `json:"first"`
	Last    int64    `json:"last"`
}

type boxDeniedList struct {
	Readable bool         `json:"readable"` // false: only an administrator may read the log of macOS, so the newest are missing
	Rows     []boxRefusal `json:"rows"`
}

// readDenied: what the box refused; nil when that cannot be told now. The names in it are chosen by whoever runs code in the site.
func readDenied(a *core.App, name string) *boxDeniedList {
	var d boxDeniedList
	if _, ok := a.LabData([]string{"isolate", "denied", "--json", name}, boxDenied, &d); !ok {
		return nil
	}
	out := make([]boxRefusal, 0, len(d.Rows))
	for _, x := range d.Rows {
		x.Program, x.Op, x.What = store.Clean(core.Scrub(x.Program), 64), store.Clean(x.Op, 64), store.Clean(core.Scrub(x.What), 400)
		if x.Never || len(x.Offer) != 2 || !placeOK(x.Offer[0], x.Offer[1]) {
			x.Offer = nil
		}
		out = append(out, x)
	}
	d.Rows = out
	return &d
}

// IsolateGet: GET /api/sites/{name}/isolate.
func IsolateGet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	all, known, ok := BoxStates(a, name)
	st, there := all[name]
	if !ok || known && !there {
		core.WriteError(w, 502, "gagal membaca keadaan isolasi")
		return
	}
	if !known {
		st = BoxState{State: "unknown", Allow: []boxAllowed{}}
	}
	out := map[string]any{"state": st.State, "why": st.Why, "since": st.Since, "trial_until": st.TrialUntil, "allow": st.Allow, "error": st.Error, "denied": nil, "hidden": false}
	if slices.Contains([]string{"on", "trial", "failed"}, st.State) {
		if core.AppLogRefusal(ss) != "" { // it says which files of the owner the site asked for
			out["hidden"] = true
		} else if boxed, err := isBoxed(a, name); err == nil && boxed { // turning it off was cut short: there is no list any more
			if d := readDenied(a, name); d != nil {
				out["denied"] = d
			}
		}
	}
	core.WriteJSON(w, 200, out)
}

// markIsolated fills in Isolate from the record and from what is on the disk, without asking lab: that would check every isolated site. Whether a site can be isolated
// is what look() in cli/labcli/isolate.py says. A damaged record says nothing about any site, and then none is shown as isolated.
func markIsolated(a *core.App, rows []SiteRow) {
	boxes, _ := a.Isolated()
	workers := workerDirs(a)
	for i := range rows {
		s := &rows[i]
		until, on := boxes[s.Name]
		switch {
		case !canIsolate(a, s, workers):
			s.Isolate = "no"
		case !on:
			s.Isolate = "off"
		case until > 0:
			s.Isolate = "trial"
		default:
			s.Isolate = "on"
		}
	}
}

func canIsolate(a *core.App, s *SiteRow, workers map[string]string) bool {
	dir := s.Target
	switch {
	case s.System, s.Copy != nil, s.Mode != "php" && s.Mode != "proxy":
		return false // no program of its own (static), or Apache runs it, or another box does
	case s.Mode == "proxy":
		// The app is the worker with the name of the site, or the only one in the folder with that name; any other program is not started by MacPanel.
		if dir = workers[s.Name]; dir == "" {
			own := resolved(filepath.Join(a.Wwwroot, s.Name))
			n := 0
			for _, d := range workers {
				if d == own {
					dir = d
					n++
				}
			}
			if n != 1 {
				return false
			}
		}
	}
	return !strings.HasPrefix(resolved(dir)+"/", "/Volumes/")
}

func resolved(p string) string {
	if real, err := filepath.EvalSymlinks(p); err == nil {
		return real
	}
	return filepath.Clean(p)
}

// workerDirs: the folder of every worker, by its name, also of one that is turned off.
func workerDirs(a *core.App) map[string]string {
	out := map[string]string{}
	for _, dir := range workerPlaces {
		files, _ := filepath.Glob(filepath.Join(a.Home, dir, workerFile+"*.plist"))
		for _, f := range files {
			name := strings.TrimSuffix(strings.TrimPrefix(filepath.Base(f), workerFile), ".plist")
			b, err := os.ReadFile(f)
			if m := workDirRE.FindStringSubmatch(string(b)); err == nil && m != nil && out[name] == "" {
				out[name] = resolved(html.UnescapeString(m[1]))
			}
		}
	}
	return out
}

// ---------- what the owner decides ----------

// isolateJob: it takes up to a few minutes (everything of the site starts again, and back again when that fails), so the page follows it as a job.
func isolateJob(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, action, detail string, args ...string) {
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), action, detail, append([]string{"isolate"}, args...), ""))
}

// IsolateOn: POST /api/sites/{name}/isolate/on {trial}. It only closes something, so it does not ask for the password. Going back from closed to a trial would
// open it again: that takes turning it off first.
func IsolateOn(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct {
		Trial bool `json:"trial"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	all, known := a.Isolated()
	if !known {
		core.WriteError(w, 409, errBoxRecord.Error())
		return
	}
	if !in.Trial {
		isolateJob(a, w, r, ss, "isolate_on", name, "on", name)
		return
	}
	if until, on := all[name]; on && until <= a.Now().Unix() {
		core.WriteError(w, 409, "situs ini sudah terisolasi. Matikan dulu bila ingin mencobanya 7 hari")
		return
	}
	isolateJob(a, w, r, ss, "isolate_trial", name, "on", name, "--trial")
}

// IsolateOff: POST /api/sites/{name}/isolate/off.
func IsolateOff(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	isolateJob(a, w, r, ss, "isolate_off", name, "off", name)
}

// placeOK: something that can be allowed, as it may be passed on. Whether it is too wide or never possible is for the CLI to say.
func placeOK(kind, what string) bool {
	if kind == "port" {
		n, err := strconv.Atoi(what)
		return err == nil && core.NumRE.MatchString(what) && n > 0 && n < 65536
	}
	return (kind == "read" || kind == "write") && len(what) <= maxPlace && filepath.IsAbs(what) && filepath.Clean(what) == what && strings.ToValidUTF8(what, "") == what &&
		!strings.ContainsFunc(what, func(c rune) bool { return !unicode.IsPrint(c) })
}

// decodePlace reads {kind, what} for allow and revoke.
func decodePlace(w http.ResponseWriter, kind, what string) bool {
	if !slices.Contains(core.BoxKinds, kind) {
		core.WriteError(w, 400, "jenis izin: read, write, atau port")
		return false
	}
	if !placeOK(kind, what) {
		core.WriteError(w, 400, "isi izin harus path lengkap sebuah folder, atau port 1-65535")
		return false
	}
	return true
}

// IsolateAllow: POST /api/sites/{name}/isolate/allow {kind, what}. Opens one folder or one port of this Mac to the site.
func IsolateAllow(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct{ Kind, What string }
	if !core.DecodeJSON(w, r, &in) || !decodePlace(w, in.Kind, in.What) || !a.RequireStepUp(w, ss) {
		return
	}
	isolateJob(a, w, r, ss, "isolate_allow", name+" "+in.Kind+"="+in.What, "allow", name, in.Kind, in.What)
}

// IsolateRevoke: POST /api/sites/{name}/isolate/revoke {kind, what}. Closing it again needs no password.
func IsolateRevoke(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct{ Kind, What string }
	if !core.DecodeJSON(w, r, &in) || !decodePlace(w, in.Kind, in.What) {
		return
	}
	isolateJob(a, w, r, ss, "isolate_revoke", name+" "+in.Kind+"="+in.What, "revoke", name, in.Kind, in.What)
}

// boxTime: how much longer opening a site may take when it is isolated first. That can start its PHP and its app twice: once in the box, and once more outside it
// when they do not work there.
const boxTime = 3 * time.Minute

// withIsolation adds what the owner chose while opening a site: without a choice the CLI isolates it first. detail is for the Activity page.
func withIsolation(want *bool, limit time.Duration, detail string, args ...string) (time.Duration, string, []string) {
	if want == nil || *want {
		return limit + boxTime, detail, args
	}
	return limit, detail + " isolate=off", append(args, "--no-isolate")
}
