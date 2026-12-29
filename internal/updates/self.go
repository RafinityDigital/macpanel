package updates

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/version"
)

// MacPanel updates itself. `macpanel update apply panel` starts a launchd job of its own (cli/labcli/updater/run.py), because this process is replaced halfway. What
// that job writes down is read here directly, so that the page has an answer before, during and after the restart.

// SelfRun: the last update of MacPanel. State "" = never. Step and Error are codes that the UI translates.
type SelfRun struct {
	State   string `json:"state"`
	Step    string `json:"step"`
	From    string `json:"from"`
	To      string `json:"to"`
	Error   string `json:"error"`
	Started int64  `json:"started"`
	Ended   int64  `json:"ended"`
}

// selfStale: the job touches its state every few seconds; much older means that it is gone and its process number belongs to something else.
const selfStale = 10 * time.Minute

var (
	selfStateOK = map[string]bool{"running": true, "ok": true, "failed": true, "undone": true, "broken": true}
	selfStepOK  = map[string]bool{"build": true, "wait": true, "save": true, "install": true, "check": true, "undo": true}
	selfErrOK   = map[string]bool{"": true, "busy": true, "code": true, "download": true, "package": true, "build": true, "save": true, "changed": true, "start": true, "checks": true, "unknown": true}
)

func selfFile(home string) string {
	return filepath.Join(home, ".config/macminiops/self-update/state.json")
}

// ReadSelf reads the state of the last update. "cut" = it was running, but its process is gone (the Mac restarted).
func ReadSelf(home string, now time.Time) SelfRun {
	f := selfFile(home)
	fi, err := os.Stat(f)
	if err != nil || fi.Size() > 64<<10 {
		return SelfRun{}
	}
	b, err := os.ReadFile(f)
	if err != nil {
		return SelfRun{}
	}
	var raw struct {
		SelfRun
		PID int `json:"pid"`
	}
	if json.Unmarshal(b, &raw) != nil || !selfStateOK[raw.State] || !verRE.MatchString(raw.From) || !verRE.MatchString(raw.To) {
		return SelfRun{}
	}
	r := raw.SelfRun
	if !selfStepOK[r.Step] {
		r.Step = "build"
	}
	if !selfErrOK[r.Error] {
		r.Error = "unknown"
	}
	if r.State == "running" && (raw.PID < 2 || syscall.Kill(raw.PID, 0) == syscall.ESRCH || now.Sub(fi.ModTime()) > selfStale) {
		r.State = "cut"
	}
	return r
}

// selfLog: the end of the log, only for the page of the update.
func selfLog(home string) string {
	const keep = 24 << 10
	f, err := os.Open(filepath.Join(home, "Library/Logs/macminiops-self-update.log"))
	if err != nil {
		return ""
	}
	defer f.Close()
	if fi, err := f.Stat(); err == nil && fi.Size() > keep {
		_, _ = f.Seek(-keep, io.SeekEnd)
	}
	b, _ := io.ReadAll(io.LimitReader(f, keep))
	return strings.ToValidUTF8(core.Scrub(store.CompactProgress(string(b))), "")
}

// SelfGet: the state of the last update of MacPanel and the version that is running.
func SelfGet(a *core.App, w http.ResponseWriter, _ *http.Request, ss *store.Session) {
	now := a.Now()
	r := ReadSelf(a.Home, now)
	log := ""
	if r.State != "" && ss.Role == "admin" {
		log = selfLog(a.Home)
	}
	core.WriteJSON(w, 200, map[string]any{"run": r, "version": version.Version, "now": now.Unix(), "log": log})
}

// ---- is there a new version

const (
	newsFirst = 2 * time.Minute // not at once: after a restart of the Mac the network may still be coming up
	newsEvery = 12 * time.Hour
	newsRetry = time.Hour
)

type selfNews struct {
	mu sync.Mutex
	to string
	at int64 // when somebody looked, 0 = not since the panel started
}

// setNews remembers the version that is waiting; "" = none.
func setNews(a *core.App, to string) {
	n := core.Local[selfNews](a, "self-news")
	n.mu.Lock()
	n.to, n.at = to, a.Now().Unix()
	n.mu.Unlock()
}

func newsAt(a *core.App) int64 {
	n := core.Local[selfNews](a, "self-news")
	n.mu.Lock()
	defer n.mu.Unlock()
	return n.at
}

// NewPanelVersion: the MacPanel version that can be installed, "" when there is none (or nobody has looked yet).
func NewPanelVersion(a *core.App) string {
	n := core.Local[selfNews](a, "self-news")
	n.mu.Lock()
	defer n.mu.Unlock()
	return n.to
}

// NewsKnown: somebody has looked for a new version since the panel started.
func NewsKnown(a *core.App) bool { return newsAt(a) != 0 }

// noteNews takes over what the Updates page has just read, so that the bell and the page agree.
func noteNews(a *core.App, c Check) {
	to := ""
	for _, i := range c.Items {
		if i.Kind == "panel" {
			to = i.To
		}
	}
	if to != "" || c.Panel != "" { // without a compared version nothing is known
		setNews(a, to)
	}
}

// LookForNews asks lab whether there is a new version. False = it could not be read.
func LookForNews(a *core.App) bool {
	res := a.RunLabTimeout([]string{"update", "panel", "--json"}, "", a.Timeout)
	var n struct {
		OK     bool   `json:"ok"`
		Latest string `json:"latest"`
		Behind int    `json:"behind"`
	}
	if res.Code != 0 || json.Unmarshal([]byte(jsonPart(res.Out)), &n) != nil || !n.OK {
		return false
	}
	if n.Behind > 0 && verRE.MatchString(n.Latest) {
		setNews(a, n.Latest)
	} else {
		setNews(a, "")
	}
	return true
}

// RunNews looks for a new version of MacPanel twice a day.
func RunNews(ctx context.Context, a *core.App) {
	wait := newsFirst
	for {
		select {
		case <-ctx.Done():
			return
		case <-time.After(wait):
		}
		if wait = newsEvery; !LookForNews(a) {
			wait = newsRetry
		}
	}
}
