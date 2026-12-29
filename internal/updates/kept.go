package updates

import (
	"bytes"
	"encoding/json"
	"errors"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/version"
)

// The update check and the list of installed packages take lab up to half a minute (brew, npm, GitHub). So a page gets the last answer at once, with its time,
// and when that is old one new read runs behind it, for everybody who asks. Installing never relies on such an answer: lab works out its plan again.

// CheckTTL: how long an answer counts as new. The list of updates rarely changes within minutes. ?fresh=1 (the Check again button) always reads again.
const CheckTTL = 30 * time.Minute

// failedCheckTTL: the same after a read that failed, or that could not reach some of the sources.
const failedCheckTTL = 2 * time.Minute

const maxSaved = 1 << 20

// BrewOpt holds one link per installed formula, to the version that is in use.
var BrewOpt = "/opt/homebrew/opt"

// linked: the version of a formula that is in use now, "" when that cannot be seen.
func linked(formula string) string {
	to, err := os.Readlink(filepath.Join(BrewOpt, formula))
	if err != nil {
		return ""
	}
	return filepath.Base(to)
}

// change: what happened to the packages after an answer was read. Without any field: something, nobody knows what.
type change struct {
	target  string // an update ran, whether it worked or not: its target
	pin     string // this formula was pinned or unpinned
	removed string // this package was removed
	cask    bool
	orphans bool // the unused libraries were removed
	restart bool // the panel was off, so anything may have happened
}

// answer is one of the two lists.
type answer interface {
	after(c change) answer
	// fill adds what the last answer said about the sources that could not be read this time. False = there were such sources.
	fill(last answer) (answer, bool)
	// body is what the page gets, compared with the versions that are in use now.
	body() map[string]any
}

// source: where a list comes from. key names its state in App and its copy on disk.
type source struct {
	key   string
	args  []string
	parse func(out string) (answer, error)
}

var (
	checkSource = source{"updates-check", []string{"update", "check", "--json"}, func(out string) (answer, error) { return ParseCheck(out) }}
	invSource   = source{"updates-inventory", []string{"update", "inventory", "--json"}, func(out string) (answer, error) {
		rows, err := ParseInventory(out)
		return inventory{rows, ParseInventoryOrphans(out)}, err
	}}
)

// outcome of a request for an answer. Each page has its own text for the ones that are not ok.
type outcome int

const (
	ok outcome = iota
	labFailed
	notJSON
	leftEarly // the browser did not wait
)

// keeper holds the last answer of one source.
type keeper struct {
	mu     sync.Mutex
	loaded bool // the copy on disk was looked at
	last   answer
	at     time.Time
	due    time.Time // from then on a new read is wanted
	failed bool      // the newest read gave nothing, so last is older than it should be
	run    *reading  // nil = no read is busy
}

type reading struct {
	done    chan struct{}
	result  outcome
	changes []change // what happened while it was busy: it may have seen the packages from before that
}

// start begins a read, unless one is busy. The caller holds k.mu.
func (k *keeper) start(a *core.App, s source) *reading {
	if k.run != nil {
		return k.run
	}
	r := &reading{done: make(chan struct{})}
	k.run = r
	a.BG.Add(1)
	go func() {
		defer a.BG.Done()
		res := a.RunLabTimeout(s.args, "", a.Timeout)
		got, err := s.parse(res.Out)
		k.mu.Lock()
		defer k.mu.Unlock()
		defer close(r.done)
		k.run = nil
		if res.Code != 0 {
			r.result = labFailed
		} else if err != nil {
			r.result = notJSON
		}
		k.failed = r.result != ok
		wait := failedCheckTTL
		if !k.failed {
			if c, is := got.(Check); is {
				noteNews(a, c)
			}
			var whole bool
			if k.last, whole = got.fill(k.last); whole {
				wait = CheckTTL
			}
			for _, c := range r.changes {
				k.last = k.last.after(c)
			}
			k.at = a.Now()
		}
		k.due = a.Now().Add(wait)
		if len(r.changes) > 0 {
			k.due = time.Time{}
		} else if !k.failed {
			k.save(a, s, res.Out)
		}
	}()
	return r
}

// get gives the last answer to use, and starts a read when it is old. It only waits when there is no answer yet, or when the caller wants the newest (fresh).
// After ok the caller holds k.mu.
func (k *keeper) get(a *core.App, s source, fresh bool, gone <-chan struct{}) outcome {
	k.mu.Lock()
	k.load(a, s)
	if fresh || k.last == nil {
		r := k.start(a, s)
		k.mu.Unlock()
		select {
		case <-r.done:
		case <-gone:
			return leftEarly
		}
		if r.result != ok {
			return r.result
		}
		k.mu.Lock()
	}
	if !a.Now().Before(k.due) {
		k.start(a, s)
	}
	return ok
}

// reply is the body for the page. checking = a read is busy, so a newer answer follows; failed = the newest read gave nothing.
func reply(a *core.App, s source, r *http.Request) (map[string]any, outcome) {
	k := core.Local[keeper](a, s.key)
	if res := k.get(a, s, r.URL.Query().Get("fresh") == "1", r.Context().Done()); res != ok {
		return nil, res
	}
	defer k.mu.Unlock()
	body := k.last.body()
	body["checked"], body["checking"], body["failed"] = k.at.Unix(), k.run != nil, k.failed
	return body, ok
}

// packagesChanged takes the rows that c is about out of both answers, and makes the next page read again.
func packagesChanged(a *core.App, c change) {
	for _, s := range []source{checkSource, invSource} {
		k := core.Local[keeper](a, s.key)
		k.mu.Lock()
		k.load(a, s)
		if k.last != nil {
			k.last = k.last.after(c)
		}
		k.due = time.Time{}
		if k.run != nil {
			k.run.changes = append(k.run.changes, c)
		}
		k.mu.Unlock()
	}
}

// ForgetCheck: packages changed outside the panel (the automatic updates).
func ForgetCheck(a *core.App) { packagesChanged(a, change{}) }

// ---- the copy on disk, for the first page after a restart of the panel

type savedAnswer struct {
	Version string          `json:"version"` // of the panel that wrote it
	At      int64           `json:"at"`
	Out     json.RawMessage `json:"out"` // as lab gave it, so reading it back goes through the same filter
}

func savedFile(a *core.App, s source) string {
	return filepath.Join(a.Home, ".config/macminiops/panel", s.key+".json")
}

// save: without a copy the first page after a restart only waits longer, so a failure is not reported.
func (k *keeper) save(a *core.App, s source, out string) {
	b, err := json.Marshal(savedAnswer{version.Version, k.at.Unix(), json.RawMessage(out)})
	f := savedFile(a, s)
	if err != nil || os.MkdirAll(filepath.Dir(f), 0o700) != nil {
		return
	}
	tmp, err := os.CreateTemp(filepath.Dir(f), "."+s.key+"-*") // 0600
	if err != nil {
		return
	}
	_, err = tmp.Write(b)
	if errors.Join(err, tmp.Close()) != nil || os.Rename(tmp.Name(), f) != nil {
		_ = os.Remove(tmp.Name())
	}
}

// load reads the copy once, after a start of the panel. It may be old or damaged, so it always leads to a new read. The caller holds k.mu.
func (k *keeper) load(a *core.App, s source) {
	if k.loaded {
		return
	}
	k.loaded = true
	f := savedFile(a, s)
	fi, err := os.Lstat(f)
	if err != nil || !fi.Mode().IsRegular() || fi.Size() > maxSaved {
		return
	}
	b, err := os.ReadFile(f)
	var d savedAnswer
	if err != nil || json.Unmarshal(b, &d) != nil || d.Version != version.Version || d.At <= 0 || d.At > a.Now().Unix() || !bytes.HasPrefix(d.Out, []byte("{")) {
		return
	}
	if got, err := s.parse(string(d.Out)); err == nil {
		k.last, k.at = got.after(change{restart: true}), time.Unix(d.At, 0)
	}
}

// ---- the update check

// formula: whether BrewOpt can tell which version of this row is in use.
func (r UpdateRow) formula() bool { return r.Source == "homebrew" && !strings.Contains(r.Target, ":") }

func (c Check) after(ch change) answer {
	rows := []UpdateRow{}
	for _, r := range c.Items {
		done := r.Target == ch.target || r.Target == ch.removed && !ch.cask || ch.target == "lib:all" && r.Kind == "lib" && r.Skip == ""
		if done && !(r.formula() && linked(r.Target) == r.From) { // a formula that is still at the old version was not updated
			continue
		}
		r.Changed = r.Changed || r.Target == ch.pin || ch.restart && !r.formula() && r.Kind != "panel"
		rows = append(rows, r)
	}
	c.Items = rows
	return c
}

func (c Check) fill(last answer) (answer, bool) {
	old, _ := last.(Check)
	for _, e := range c.Errors { // homebrew, mise, npm:<app>, docker:<app> or panel
		for _, r := range old.Items {
			if e == r.Source || e == r.Target {
				c.Items = append(c.Items, r)
			}
		}
		if e == "homebrew" && old.Pins != nil {
			c.Pins = old.Pins
		}
	}
	return c, len(c.Errors) == 0
}

// left: the rows without what is already in use, for example a formula that Homebrew updated along with another one.
func (c Check) left() []UpdateRow {
	return slices.DeleteFunc(slices.Clone(c.Items), func(r UpdateRow) bool { return r.formula() && linked(r.Target) == r.To })
}

func (c Check) body() map[string]any {
	return map[string]any{"updates": c.left(), "pins": c.Pins, "errors": c.Errors, "panel": c.Panel, "macos": c.MacOS}
}

// Waiting: how many updates can be installed now. False = that could not be read.
func Waiting(a *core.App) (int, bool) {
	k := core.Local[keeper](a, checkSource.key)
	k.mu.Lock()
	k.load(a, checkSource)
	old := !a.Now().Before(k.due)
	k.mu.Unlock()
	if k.get(a, checkSource, old, nil) != ok {
		return 0, false
	}
	defer k.mu.Unlock()
	n := 0
	for _, x := range k.last.(Check).left() {
		if x.Upgradable && !x.Pinned {
			n++
		}
	}
	return n, true
}

// ---- the installed packages

type inventory struct {
	items   []InvRow
	orphans []string // the libraries that brew autoremove would remove
}

func (v inventory) after(ch change) answer {
	rows := []InvRow{}
	for _, r := range v.items {
		gone := r.Name == ch.removed && r.Cask == ch.cask || ch.orphans && slices.Contains(v.orphans, r.Name)
		if !gone || !r.Cask && linked(r.Name) != "" {
			rows = append(rows, r)
		}
	}
	v.items = rows
	if ch.orphans {
		v.orphans = []string{}
	}
	return v
}

func (v inventory) fill(answer) (answer, bool) { return v, true }

func (v inventory) body() map[string]any {
	rows := slices.Clone(v.items)
	for i, r := range rows {
		if r.Outdated && !r.Cask && r.Latest != "" && linked(r.Name) == r.Latest {
			rows[i].Version, rows[i].Outdated = r.Latest, false
		}
	}
	return map[string]any{"items": rows, "autoremove": v.orphans}
}
