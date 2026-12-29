package updates

import (
	"bufio"
	"context"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/version"
)

// The MacPanel tab of the Updates page: which versions ran on this Mac since when, what changed in each, and what a newer one brings.

// ---- recording

const (
	noteEvery = time.Minute // an update that fails early does not restart the panel, and the next attempt overwrites its state
	logTail   = 4 << 20
	logRows   = 200
)

type installLog struct {
	mu    sync.Mutex
	start time.Time // when this panel started
}

// RunHistory records the version that has started and, from then on, every update that does not work out.
func RunHistory(ctx context.Context, a *core.App) {
	for {
		noteVersions(a)
		select {
		case <-ctx.Done():
			return
		case <-time.After(noteEvery):
		}
	}
}

func noteVersions(a *core.App) {
	l := core.Local[installLog](a, "panel-versions")
	l.mu.Lock()
	defer l.mu.Unlock()
	now := a.Now()
	if l.start.IsZero() {
		l.start = now
	}
	run := ReadSelf(a.Home, now)
	mine := run.To == version.Version
	if run.State == "running" && mine {
		return // the updater is still checking this panel, and puts the old version back when something is wrong
	}
	if a.Store.SeedPanelVersions(versionsInLog(a.Home, now)) != nil {
		return // tried again in a minute
	}
	_ = a.Store.AddPanelVersion(store.PanelVersion{At: l.start.Unix(), Version: version.Version, Commit: version.Commit, Built: version.Built})
	switch {
	case run.Started <= 0:
	case run.State == "ok", run.State == "cut" && mine: // cut off after the new version had started
		_ = a.Store.ForgetCutUpdate(run.Started)
	case run.State == "failed", run.State == "undone", run.State == "broken", run.State == "cut":
		_ = a.Store.AddFailedUpdate(store.PanelVersion{At: max(run.Ended, run.Started), Version: run.To, From: run.From, Result: run.State, Error: run.Error, Run: run.Started})
	}
}

// startRE: the line that the panel writes when it starts (versionText in cmd/panel/main.go), in either language.
var startRE = regexp.MustCompile(`^MacPanel ((?:v\d{1,4}(?:\.\d{1,4}){1,3}(?:-\d{1,6}-g[0-9a-f]{4,40})?|[0-9a-f]{7,40})(?:-dirty)?) \(commit ([0-9a-f]{4,40}), (?:dibangun|built) (\d{4}-\d{2}-\d{2} \d{2}:\d{2})\)$`)

// firstBuild is before the first release, so an earlier time comes from a clock that was wrong.
var firstBuild = time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)

// versionsInLog gives a panel that is new to this history something to start with. The log has no time of its own, only when each version was built, which is
// moments before it was installed. It may have been cut, and anything can be in it: only whole lines of the known form count, and only while time goes forward.
func versionsInLog(home string, now time.Time) []store.PanelVersion {
	f, err := os.Open(filepath.Join(home, "Library/Logs/panel.log"))
	if err != nil {
		return nil
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil || !fi.Mode().IsRegular() {
		return nil
	}
	if fi.Size() > logTail {
		_, _ = f.Seek(-logTail, io.SeekEnd)
	}
	var out []store.PanelVersion
	r := bufio.NewReaderSize(io.LimitReader(f, logTail), 4<<10)
	for part := false; ; {
		line, more, err := r.ReadLine()
		if err != nil {
			break
		}
		whole := !part && !more
		part = more
		m := startRE.FindSubmatch(line)
		if !whole || m == nil {
			continue
		}
		v := store.PanelVersion{Version: string(m[1]), Commit: string(m[2])}
		at, err := time.ParseInLocation("2006-01-02 15:04", string(m[3]), time.Local)
		if err != nil || at.Before(firstBuild) || at.After(now) {
			continue
		}
		v.At, v.Built = at.Unix(), at.Unix()
		if n := len(out); n > 0 && (out[n-1].Version == v.Version && out[n-1].Commit == v.Commit || v.At < out[n-1].At) {
			continue
		}
		out = append(out, v)
	}
	return out[max(0, len(out)-logRows):]
}

// ---- the notes of a newer version

// upstream: what `macpanel update panel --notes` says about the release branch, as the last check fetched it.
type upstream struct {
	OK      bool              `json:"ok"`
	Version string            `json:"version"`
	Checked int64             `json:"checked"`
	URL     string            `json:"url"`
	Notes   map[string]string `json:"notes"`
}

const (
	notesTimeout = 20 * time.Second
	notesTTL     = 10 * time.Minute
	notesRetry   = time.Minute // after a read that failed: pages that open meanwhile do not each wait for the next failure
)

type notesCache struct {
	mu   sync.Mutex
	last upstream
	key  string
	at   time.Time
}

func panelRepo(a *core.App) string { return filepath.Join(a.Root, "server/panel") }

// readUpstream asks lab, which only reads the clone. The answer is used until something is fetched again.
func readUpstream(a *core.App) upstream {
	c := core.Local[notesCache](a, "panel-notes")
	c.mu.Lock()
	defer c.mu.Unlock()
	key := NewPanelVersion(a)
	if fi, err := os.Stat(filepath.Join(panelRepo(a), ".git/FETCH_HEAD")); err == nil {
		key += fi.ModTime().String()
	}
	now := a.Now()
	ttl := notesRetry
	if c.last.OK {
		ttl = notesTTL
	}
	if age := now.Sub(c.at); c.key == key && age >= 0 && age < ttl {
		return c.last
	}
	var u upstream
	if _, ok := a.LabData([]string{"update", "panel", "--notes"}, notesTimeout, &u); !ok || !u.OK || !verRE.MatchString(u.Version) {
		u = upstream{}
	}
	if !homeRE.MatchString(u.URL) {
		u.URL = ""
	}
	if u.Checked < 0 || u.Checked > now.Unix() {
		u.Checked = 0
	}
	c.last, c.key, c.at = u, key, now
	return u
}

// ---- the page

// Install: Version is the whole one, which can have commits after the release.
type Install struct {
	At      int64  `json:"at"`
	Version string `json:"version"`
}

// Attempt: an update that did not work out. Result and Error are the codes of SelfRun.
type Attempt struct {
	At     int64  `json:"at"`
	To     string `json:"to"`
	Result string `json:"result"`
	Error  string `json:"error"`
}

// Entry is one version. State: "now"; "installed" before; "skipped" = it never ran here; "" = from before the first version that was recorded, so nobody knows.
type Entry struct {
	Release
	State    string    `json:"state"`
	Installs []Install `json:"installs"` // the newest first
	Attempts []Attempt `json:"attempts"` // updates that failed while this version was running, the newest first
}

const maxPerEntry = 20

// timeline puts what happened on this Mac next to the releases. The first list has the versions above the running one that are not installed yet (newer), the
// second one everything else, both with the newest version first. A version that is in no file still has its place, without notes.
func timeline(running string, installed, newer []Release, rows []store.PanelVersion, now int64) (news, history []Entry) {
	cur := versionOf(running)
	var all []*Entry
	byNums := map[release]*Entry{}
	byName := map[string]*Entry{}
	place := func(r Release, after *Entry) *Entry {
		e := &Entry{Release: r, Installs: []Install{}, Attempts: []Attempt{}}
		v := versionOf(r.Version)
		at := len(all)
		if v.ok {
			byNums[v] = e
			at = slices.IndexFunc(all, func(x *Entry) bool { o := versionOf(x.Version); return o.ok && o.cmp(v) < 0 })
		} else {
			byName[r.Version] = e
			if after != nil {
				at = slices.Index(all, after)
			}
		}
		if at < 0 {
			at = len(all)
		}
		all = slices.Insert(all, at, e)
		return e
	}
	isNew := map[*Entry]bool{}
	for _, r := range newer {
		if cur.ok && versionOf(r.Version).cmp(cur.base()) > 0 {
			isNew[place(r, nil)] = true
		}
	}
	unused := map[release]Release{} // notes in the installed code of versions above the one that is running
	for _, r := range installed {
		v := versionOf(r.Version)
		if cur.ok && v.cmp(cur.base()) > 0 {
			unused[v] = r
		} else if byNums[v] == nil {
			place(r, nil)
		}
	}
	var last *Entry
	entry := func(name string) *Entry {
		v := versionOf(name).base()
		if !v.ok {
			if e := byName[name]; e != nil {
				return e
			}
			return place(Release{Version: name, Intro: []string{}, Sections: []Section{}}, last)
		}
		if e := byNums[v]; e != nil {
			return e
		}
		r, known := unused[v]
		if !known {
			r = Release{Version: buildRE.FindStringSubmatch(name)[1], Intro: []string{}, Sections: []Section{}}
		}
		return place(r, nil)
	}
	when := func(at int64) int64 {
		if at > now {
			return 0 // recorded while the clock was ahead
		}
		return max(at, 0)
	}
	var first release
	for _, r := range rows {
		if r.Run != 0 {
			continue
		}
		last = entry(r.Version)
		last.State = "installed"
		last.Installs = slices.Insert(last.Installs, 0, Install{when(r.At), r.Version})
		if v := versionOf(r.Version).base(); v.ok && (!first.ok || v.cmp(first) < 0) {
			first = v
		}
	}
	entry(running).State = "now"
	for _, r := range rows {
		if r.Run != 0 {
			e := entry(r.From)
			e.Attempts = append(e.Attempts, Attempt{when(r.At), r.Version, r.Result, r.Error})
		}
	}
	news, history = []Entry{}, []Entry{}
	for _, e := range all {
		slices.SortStableFunc(e.Attempts, func(x, y Attempt) int { return int(y.At - x.At) })
		e.Installs, e.Attempts = e.Installs[:min(len(e.Installs), maxPerEntry)], e.Attempts[:min(len(e.Attempts), maxPerEntry)]
		if v := versionOf(e.Version); e.State == "" && v.ok && first.ok && v.cmp(first) > 0 {
			e.State = "skipped"
		}
		if isNew[e] {
			news = append(news, *e)
		} else {
			history = append(history, *e)
		}
	}
	return news, history
}

// The answers to "is this the latest version".
const (
	statusLatest  = "latest"
	statusNew     = "new"
	statusUnknown = "unknown" // nobody has looked yet, or it could not be read
	statusNoGit   = "nogit"   // installed from an archive, so there is nothing to compare with
)

// VersionsGet fetches nothing: whether there is a new version comes from the last check, with its time.
func VersionsGet(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	lang := r.URL.Query().Get("lang")
	if changelogs[lang] == "" {
		core.WriteError(w, 400, "kode bahasa tidak valid")
		return
	}
	noteVersions(a)
	rows, err := a.Store.PanelVersions()
	if err != nil {
		core.WriteError(w, 500, "riwayat versi tidak bisa dibaca")
		return
	}
	now, running := a.Now().Unix(), version.Version
	status, to, up := statusNoGit, "", upstream{}
	if _, err := os.Lstat(filepath.Join(panelRepo(a), ".git")); err == nil {
		status, up = statusUnknown, readUpstream(a)
		cur, latest := versionOf(running), versionOf(up.Version)
		up.Checked = max(up.Checked, newsAt(a))
		if n := NewPanelVersion(a); n != "" && n != running {
			to = n
		} else if up.Checked > 0 && cur.ok && latest.ok && latest.cmp(cur) > 0 {
			to = up.Version
		}
		if to != "" {
			status = statusNew
		} else if up.Checked > 0 && (up.Version == running || cur.ok && latest.ok) {
			status = statusLatest
		}
	}
	var newer []Release
	if to != "" {
		newer = notesIn(lang, up.Notes)
	}
	news, history := timeline(running, notesIn(lang, readChangelogs(panelRepo(a))), newer, rows, now)
	since, first := version.Built, int64(0)
	for _, x := range rows {
		if x.Run != 0 {
			continue
		}
		if first == 0 {
			first = x.At
		}
		if x.Version == running && versionOf(running).ok {
			since = x.At
		}
	}
	if since > now {
		since = 0
	}
	core.WriteJSON(w, 200, map[string]any{
		"version": running, "since": since, "status": status, "latest": to, "url": up.URL, "checked": up.Checked,
		"first": first, "news": news, "history": history,
	})
}
