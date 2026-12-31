package sites

import (
	"bytes"
	"cmp"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

func SiteStats(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	core.LabJSON(a, w, []string{"sys", "stats", name}, 60e9, "gagal membaca log situs")
}

const (
	logWindow  = 1 << 20 // read from the end of one log file
	maxLogDir  = 5000    // storage/logs entries looked at
	nginxWidth = 600     // length of one nginx log line
	appWidth   = 4000    // an app error line holds the message, then the query, and only then the file path
)

// tailOf reads the lines at the end of a file, at most logWindow. size is its size when opened. A file emptied after that (logrotate copytruncate) is read
// again from the start: nothing is left at the old position, and "the log is empty" would be wrong.
func tailOf(f io.ReaderAt, size int64) ([]string, error) {
	off := max(0, size-logWindow)
	b, err := io.ReadAll(io.NewSectionReader(f, off, logWindow))
	if err == nil && len(b) == 0 && off > 0 {
		off = 0
		b, err = io.ReadAll(io.NewSectionReader(f, 0, logWindow))
	}
	if err != nil {
		return nil, err
	}
	if off > 0 {
		if i := bytes.IndexByte(b, '\n'); i >= 0 {
			b = b[i+1:]
		}
	}
	s := strings.TrimRight(strings.ToValidUTF8(string(b), "\uFFFD"), "\n")
	if s == "" {
		return []string{}, nil
	}
	return strings.Split(s, "\n"), nil
}

// tailFile is tailOf for files in the panel's own log folder (nginx, PHP-FPM).
func tailFile(path string) ([]string, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil {
		return nil, err
	}
	return tailOf(f, fi.Size())
}

func lastN(lines []string, n int) []string { return lines[max(0, len(lines)-n):] }

// ---------- logs that all sites share ----------

// lastMatches returns the newest n lines that pick accepts, oldest first. It goes back through the whole log: on a busy Mac the last line of a quiet site is far
// from the end, and "nothing logged" would be wrong.
func lastMatches(path string, n int, pick func(line []byte) (string, bool)) ([]string, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil {
		return nil, err
	}
	out := []string{}
	var rest []byte // the end of a line that starts in the block before
	for end := fi.Size(); end > 0 && len(out) < n; {
		from := max(0, end-logWindow)
		b := make([]byte, end-from)
		k, err := f.ReadAt(b, from)
		if err != nil && err != io.EOF { // io.EOF: emptied since it was opened
			return nil, err
		}
		b, end = append(b[:k], rest...), from
		if from > 0 {
			i := bytes.IndexByte(b, '\n')
			if i < 0 {
				rest = b
				continue
			}
			rest, b = b[:i], b[i+1:]
		}
		for len(b) > 0 && len(out) < n {
			i := bytes.LastIndexByte(b, '\n')
			if l := b[i+1:]; len(l) > 0 {
				if s, ok := pick(l); ok {
					out = append(out, s)
				}
			}
			b = b[:max(i, 0)]
		}
	}
	slices.Reverse(out)
	return out, nil
}

// visitOf picks the visits to one site from the log of a.SitesLog and writes them the way nginx writes an access log. nginx escapes the quotes in what a visitor
// sends, so an address or a browser name cannot pass for the name of another site.
func visitOf(name string) func([]byte) (string, bool) {
	mark := []byte(`,"h":"` + name + `.`)
	return func(raw []byte) (string, bool) {
		var l struct {
			T     float64 `json:"t"`
			IP    string  `json:"ip"`
			M     string  `json:"m"`
			U     string  `json:"u"`
			S     int     `json:"s"`
			B     int64   `json:"b"`
			From  string  `json:"f"`
			Agent string  `json:"a"`
		}
		if !bytes.Contains(raw, mark) || json.Unmarshal(raw, &l) != nil {
			return "", false
		}
		at := time.Unix(int64(l.T), 0).Format("02/Jan/2006:15:04:05 -0700")
		return fmt.Sprintf(`%s - - [%s] "%s %s" %d %d "%s" "%s"`, l.IP, at, l.M, l.U, l.S, l.B, cmp.Or(l.From, "-"), cmp.Or(l.Agent, "-")), true
	}
}

// ownVisit leaves the checks of the panel itself out of the log that only this site writes: twice a minute, they would be nearly all of it. They come from this
// Mac; anybody else can use that browser name too, and has to stay visible.
func ownVisit(line []byte) (string, bool) {
	own := bytes.HasPrefix(line, []byte("127.0.0.1 ")) || bytes.HasPrefix(line, []byte("::1 "))
	return string(line), !own || !bytes.HasSuffix(line, []byte(`"panel-probe"`))
}

// errorOf picks the errors of one site, at its own address and at its public one (`macpanel public` names that listener <site>.public.invalid).
func errorOf(a *core.App, name string) func([]byte) (string, bool) {
	at := regexp.MustCompile(`server: ` + regexp.QuoteMeta(name) + `\.(?:` + regexp.QuoteMeta(a.TLD) + `|public\.invalid)(?:,|$)`)
	return func(line []byte) (string, bool) { return string(line), at.Match(line) }
}

// ---------- logs written by the app itself ----------

var appLogRE = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.log$`)

type appLogs struct {
	known   bool     // this project is of a kind that writes its own log
	files   []string // relative to the project folder, newest first
	outside bool     // there is one, but its symlink leaves the project folder
	err     error    // the folder could not be read, so "empty" or "no log" would be a guess
}

// siteDirs returns the folder this site serves and its project folder, both as real paths below wwwroot, or "" when it has none (proxy, custom).
// The project folder is the one its .env belongs to, so both features always look in the same place.
func siteDirs(a *core.App, name string, s SiteInfo) (docroot, dir string) {
	env, err := envPath(a, name)
	if err != nil {
		return "", ""
	}
	if docroot, err = a.UnderDev(s.Target); err != nil {
		return "", ""
	}
	return docroot, filepath.Dir(env)
}

// findAppLogs lists storage/logs/*.log (Laravel) and wp-content/debug.log (WordPress). The project controls what is in its folder, so file names only ever
// come from this list (never from the request), and once symlinks are followed each must be a regular file inside the project folder.
func findAppLogs(docroot, dir string) appLogs {
	var out appLogs
	at := map[string]time.Time{}
	inside := func(p string) (string, os.FileInfo) {
		real, err := filepath.EvalSymlinks(p)
		if errors.Is(err, os.ErrPermission) {
			out.known, out.err = true, err
		}
		if err != nil {
			return "", nil
		}
		if !strings.HasPrefix(real, dir+"/") {
			out.known, out.outside = true, true
			return "", nil
		}
		fi, err := os.Lstat(real)
		if err != nil {
			return "", nil
		}
		return real, fi
	}
	add := func(p string) {
		if real, fi := inside(p); fi != nil && fi.Mode().IsRegular() {
			rel := strings.TrimPrefix(real, dir+"/")
			at[rel] = fi.ModTime()
			out.known = true
		}
	}
	if real, fi := inside(filepath.Join(dir, "storage/logs")); fi != nil && fi.IsDir() {
		out.known = true
		d, err := os.Open(real)
		if err == nil {
			var names []string
			names, err = d.Readdirnames(maxLogDir) // io.EOF: the folder is empty
			d.Close()
			for _, n := range names {
				if appLogRE.MatchString(n) {
					add(filepath.Join(real, n))
				}
			}
		}
		if err != nil && err != io.EOF {
			out.err = err
		}
	}
	add(filepath.Join(docroot, "wp-content/debug.log"))
	for rel := range at {
		out.files = append(out.files, rel)
	}
	sort.Slice(out.files, func(i, j int) bool {
		a, b := out.files[i], out.files[j]
		if at[a].Equal(at[b]) {
			return a > b // laravel-2026-12-25.log before laravel-2026-12-24.log
		}
		return at[a].After(at[b])
	})
	return out
}

// openInside opens one file from findAppLogs through os.Root: a folder swapped for a symlink after it was listed still cannot lead out of the project.
// O_NONBLOCK: a named pipe in the log folder does not hang the panel.
func openInside(dir, rel string) (*os.File, os.FileInfo, error) {
	root, err := os.OpenRoot(dir)
	if err != nil {
		return nil, nil, err
	}
	defer func() { _ = root.Close() }()
	f, err := root.OpenFile(rel, os.O_RDONLY|syscall.O_NONBLOCK, 0)
	if err != nil {
		return nil, nil, err
	}
	fi, err := f.Stat()
	if err == nil && !fi.Mode().IsRegular() {
		err = os.ErrInvalid // a pipe, a socket or a folder
	}
	if err != nil {
		f.Close()
		return nil, nil, err
	}
	return f, fi, nil
}

// tailFirst reads the first file that still exists; one rotated away since it was listed is skipped.
func tailFirst(dir string, files []string) ([]string, string, error) {
	for _, rel := range files {
		f, fi, err := openInside(dir, rel)
		if errors.Is(err, os.ErrNotExist) {
			continue
		}
		if err != nil {
			return nil, rel, err
		}
		lines, err := tailOf(f, fi.Size())
		f.Close()
		return lines, rel, err
	}
	return []string{}, "", nil
}

// ---------- PHP-FPM log ----------

// phpLogPath: error_log of the dev pool, set by cli/labcli/php.py (POOL) in the log folder nginx also uses.
func phpLogPath(a *core.App, v string) string {
	return filepath.Join(filepath.Dir(filepath.Dir(a.ErrLog)), "php-fpm-dev-"+v+".log")
}

var phpEntryRE = regexp.MustCompile(`^\[\d{2}-[A-Z][a-z]{2}-\d{4} `)

// phpEntries keeps this site's entries from a log shared by every site on the same PHP version. One entry can span several lines (stack trace). Entries
// that name another folder in wwwroot are dropped; those that name none (an extension that failed to load) concern every site.
func phpEntries(lines, mine, roots []string) []string {
	has := func(entry, dirs []string) bool {
		for _, l := range entry {
			for _, d := range dirs {
				if d != "" && strings.Contains(l, d+"/") {
					return true
				}
			}
		}
		return false
	}
	out, from := []string{}, 0
	for i := 1; i <= len(lines); i++ {
		if i < len(lines) && !phpEntryRE.MatchString(lines[i]) {
			continue
		}
		if entry := lines[from:i]; has(entry, mine) || !has(entry, roots) {
			out = append(out, entry...)
		}
		from = i
	}
	return out
}

// ---------- what the client gets ----------

// cleanLog masks first and cuts second: a secret sliced by the width limit would no longer look like one.
func cleanLog(lines []string, width int) []string {
	out := make([]string, len(lines))
	for i, l := range lines {
		out[i] = store.Clean(strings.ReplaceAll(core.CleanLog(l), "\t", "    "), width)
	}
	return out
}

// logKind is one kind of log this site has. Kinds it does not have are not offered in the UI.
type logKind struct {
	ID  string `json:"id"`
	PHP string `json:"php,omitempty"`
	// Outside: the app has a log, but outside the project folder, so it is not read.
	Outside bool `json:"outside,omitempty"`
}

func Logs(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	n := 100
	if q := r.URL.Query().Get("n"); q != "" {
		if !core.LogN.MatchString(q) {
			core.WriteError(w, 400, "n tidak valid")
			return
		}
		n, _ = strconv.Atoi(q)
		if n < 1 || n > 500 {
			core.WriteError(w, 400, "n 1-500")
			return
		}
	}
	kind := r.URL.Query().Get("kind")
	switch kind {
	case "access", "error":
	case "app", "php":
		if no := core.AppLogRefusal(ss); no != "" {
			core.WriteError(w, 403, no)
			return
		}
	default:
		core.WriteError(w, 400, "kind: access, error, app, atau php")
		return
	}
	kinds := []logKind{{ID: "access"}, {ID: "error"}}
	var info SiteInfo
	var docroot, dir string
	var app appLogs
	boxed := false
	if core.AppLogRefusal(ss) == "" {
		conf, _ := a.SiteConf(name)
		if b, err := os.ReadFile(conf); err == nil {
			info, boxed = siteInfo(a, name, string(b)), usesBox(name, string(b))
		}
		if docroot, dir = siteDirs(a, name, info); dir != "" {
			app = findAppLogs(docroot, dir)
		}
		if app.known {
			kinds = append(kinds, logKind{ID: "app", Outside: app.outside && len(app.files) == 0})
		}
		if core.ValidPHP(info.PHP) {
			kinds = append(kinds, logKind{ID: "php", PHP: info.PHP})
		}
	}
	if (kind == "app" && !app.known) || (kind == "php" && info.PHP == "") {
		core.WriteError(w, 404, "situs ini tidak punya log jenis itu")
		return
	}

	var lines []string
	var file string
	var err error
	width := nginxWidth
	switch kind {
	case "access":
		lines, err = lastMatches(a.SitesLog(), n, visitOf(name))
		if len(lines) == 0 && (err == nil || errors.Is(err, os.ErrNotExist)) { // not there on this Mac, or emptied a moment ago
			lines, err = lastMatches(filepath.Join(a.LogDir, name+".log"), n, ownVisit)
		}
	case "error":
		lines, err = lastMatches(a.ErrLog, n, errorOf(a, name))
	case "app":
		width, err = appWidth, app.err
		if len(app.files) > 0 {
			lines, file, err = tailFirst(dir, app.files)
		}
	case "php":
		width = appWidth
		if boxed { // its PHP serves no other site, so every line is about this one
			lines, err = tailFile(a.BoxLog(name))
			break
		}
		var all []string
		all, err = tailFile(phpLogPath(a, info.PHP))
		mine := []string{dir, docroot, strings.TrimSuffix(info.Target, "/public")}
		root, _ := filepath.EvalSymlinks(a.Wwwroot)
		lines = phpEntries(all, mine, []string{a.Wwwroot, root})
	}
	// A file that does not exist yet means there are no lines yet. Other errors (permissions, disk) must be visible: the UI reads an empty list as "No errors".
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		core.WriteError(w, 500, "gagal membaca log situs")
		return
	}
	core.WriteJSON(w, 200, map[string]any{
		"kind": kind, "lines": cleanLog(lastN(lines, n), width), "kinds": kinds, "file": file,
	})
}
