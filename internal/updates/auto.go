package updates

import (
	"encoding/json"
	"errors"
	"io/fs"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Automatic updates. The LaunchAgent of lab (`macpanel update auto`) checks and installs, not the panel; the panel changes the settings, shows the state, and passes
// the result of every run on to the audit log and the notifications (see overview/autoupdate.go).

// AutoItem: one package in the result of the last run. Reason/Why are fixed codes that the UI translates.
type AutoItem struct {
	Name   string   `json:"name"`
	From   string   `json:"from"`
	To     string   `json:"to"`
	Reason string   `json:"reason,omitempty"`
	Why    string   `json:"why,omitempty"`
	Names  []string `json:"names,omitempty"`
}

// AutoRun: the result of one run.
type AutoRun struct {
	ID        int64      `json:"id"`
	At        int64      `json:"at"`
	Ended     int64      `json:"ended"`
	Late      bool       `json:"late"`
	Mode      string     `json:"mode"`
	Result    string     `json:"result"`
	Why       string     `json:"why"`
	Installed []AutoItem `json:"installed"`
	Skipped   []AutoItem `json:"skipped"`
	Failed    *AutoItem  `json:"failed"`
	Errors    []string   `json:"errors"`
	Fresh     int        `json:"fresh"`
	Push      bool       `json:"push"`
}

// AutoHold: installs are on hold after a failure until the owner resumes them.
type AutoHold struct {
	At   int64  `json:"at"`
	Name string `json:"name"`
}

// AutoStatus: the output of `macpanel update auto status --json`, already filtered.
type AutoStatus struct {
	Enabled    bool      `json:"enabled"`
	Mode       string    `json:"mode"`
	Every      string    `json:"every"`
	Day        string    `json:"day"`
	Time       string    `json:"time"`
	Now        int64     `json:"now"`
	State      string    `json:"state"`
	Next       int64     `json:"next"`
	Missed     int64     `json:"missed"`
	Retry      int64     `json:"retry"`
	Waiting    []string  `json:"waiting"`
	WaitingWhy string    `json:"waiting_why"`
	Hold       *AutoHold `json:"hold"`
	Last       *AutoRun  `json:"last"`
	BackupOK   bool      `json:"backup_ok"`
	Log        string    `json:"log"`
}

var (
	autoTimeRE  = regexp.MustCompile(`^([01][0-9]|2[0-3]):[0-5][0-9]$`)
	autoModeOK  = map[string]bool{"install": true, "notify": true}
	autoEveryOK = map[string]bool{"daily": true, "weekly": true}
	autoDayOK   = map[string]bool{"sun": true, "mon": true, "tue": true, "wed": true, "thu": true, "fri": true, "sat": true}
	autoStateOK = map[string]bool{"off": true, "on": true, "running": true, "waiting_network": true, "postponed": true, "catching_up": true, "broken": true}
	autoResOK   = map[string]bool{"ok": true, "failed": true, "gave_up": true}
	autoWhyOK   = map[string]bool{"": true, "hold": true, "backup": true, "crash": true, "interrupted": true, "network": true, "busy": true, "services": true, "failed": true, "partial": true, "timeout": true}
	// autoReasonOK: reason codes from cli/labcli/autoupdate.py; an unfamiliar one shows up as "unknown", never as safe.
	autoReasonOK = map[string]bool{
		"panel": true, "newver": true, "cask": true, "macos": true, "npm": true, "docker": true, "runtime": true, "unknown": true, "pinned": true, "database": true,
		"network": true, "security": true, "service": true, "major": true, "library": true, "blocked": true, "needs": true, "source": true, "pulls": true,
		"shared": true, "notify": true, "hold": true, "backup": true, "busy": true, "changed": true, "stopped": true,
	}
	autoNameRE = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9 @._+-]{0,59}$`)
)

// autoVerdict filters the verdict on one row: only plain Homebrew tools with the reason "safe" may show up as automatic.
func autoVerdict(r UpdateRow) (bool, string, []string) {
	ok := r.Auto && r.AutoReason == "safe" && r.Kind == "tool" && r.Source == "homebrew" && !r.Pinned && !r.Major
	if ok {
		return true, "", names(r.AutoNames)
	}
	if !autoReasonOK[r.AutoReason] {
		return false, "unknown", nil
	}
	return false, r.AutoReason, names(r.AutoNames)
}

func autoItems(in []AutoItem) []AutoItem {
	out := []AutoItem{}
	for _, i := range in {
		if !autoNameRE.MatchString(i.Name) || (i.From != "" && !verRE.MatchString(i.From)) || (i.To != "" && !verRE.MatchString(i.To)) || len(out) >= 300 {
			continue
		}
		if i.Reason != "" && !autoReasonOK[i.Reason] {
			i.Reason = "unknown"
		}
		if !autoWhyOK[i.Why] {
			i.Why = "failed"
		}
		i.Names = names(i.Names)
		out = append(out, i)
	}
	return out
}

func cleanRun(r *AutoRun) *AutoRun {
	if r == nil || r.ID < 1 || !autoResOK[r.Result] {
		return nil
	}
	if !autoWhyOK[r.Why] {
		r.Why = ""
	}
	if !autoModeOK[r.Mode] {
		r.Mode = ""
	}
	r.Installed, r.Skipped = autoItems(r.Installed), autoItems(r.Skipped)
	if r.Failed != nil {
		if f := autoItems([]AutoItem{*r.Failed}); len(f) == 1 {
			r.Failed = &f[0]
		} else {
			r.Failed = nil
		}
	}
	errs := []string{}
	for _, e := range r.Errors {
		if len(e) <= 60 && len(errs) < 10 {
			errs = append(errs, e)
		}
	}
	r.Errors = errs
	return r
}

func cleanHold(h *AutoHold) *AutoHold {
	if h != nil && h.Name != "" && !autoNameRE.MatchString(h.Name) {
		h.Name = ""
	}
	return h
}

// ParseAuto reads the output of `macpanel update auto status --json`. A setting outside the list = an error, not a guess.
func ParseAuto(out string) (AutoStatus, error) {
	var s AutoStatus
	if err := json.Unmarshal([]byte(out), &s); err != nil {
		return AutoStatus{}, err
	}
	if !autoModeOK[s.Mode] || !autoEveryOK[s.Every] || !autoDayOK[s.Day] || !autoTimeRE.MatchString(s.Time) || !autoStateOK[s.State] {
		return AutoStatus{}, errors.New("jadwal tidak valid")
	}
	w := []string{}
	for _, n := range s.Waiting {
		if n = store.Clean(n, 60); n != "" && len(w) < 5 {
			w = append(w, n)
		}
	}
	s.Waiting = w
	if !autoWhyOK[s.WaitingWhy] {
		s.WaitingWhy = ""
	}
	s.Last, s.Hold, s.Log = cleanRun(s.Last), cleanHold(s.Hold), store.Clean(s.Log, 120)
	return s, nil
}

// ReadAutoState reads the result of the last run directly from the state file of lab (without starting a process; called every minute). No file = the feature
// was never used.
func ReadAutoState(home string) (*AutoRun, *AutoHold) {
	b, err := os.ReadFile(filepath.Join(home, ".config/macminiops/auto-update-state.json"))
	if errors.Is(err, fs.ErrNotExist) || err != nil || len(b) > 1<<20 {
		return nil, nil
	}
	var raw struct {
		Last *AutoRun  `json:"last"`
		Hold *AutoHold `json:"hold"`
	}
	if json.Unmarshal(b, &raw) != nil {
		return nil, nil
	}
	return cleanRun(raw.Last), cleanHold(raw.Hold)
}

func autoReply(a *core.App, w http.ResponseWriter, args []string, timeout time.Duration) bool {
	res := a.RunLabTimeout(args, "", timeout)
	if res.Code != 0 {
		core.WriteError(w, 422, labError(res, "gagal membaca pembaruan otomatis"))
		return false
	}
	s, err := ParseAuto(jsonPart(res.Out))
	if err != nil {
		core.WriteError(w, 502, "gagal membaca pembaruan otomatis")
		return false
	}
	core.WriteJSON(w, 200, s)
	return true
}

// AutoGet: settings and state of the automatic updates (read-only).
func AutoGet(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	autoReply(a, w, []string{"update", "auto", "status", "--json"}, a.Timeout)
}

// AutoSet: turn on, turn off, or change the mode and the schedule. Every value must be sent and is validated here, then again by lab. Runs directly (not as a
// job): it does not wait for the queue of updates, which can run for half an hour.
func AutoSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Enabled *bool  `json:"enabled"`
		Mode    string `json:"mode"`
		Every   string `json:"every"`
		Day     string `json:"day"`
		Time    string `json:"time"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Enabled == nil || !autoModeOK[in.Mode] || !autoEveryOK[in.Every] || !autoDayOK[in.Day] || !autoTimeRE.MatchString(in.Time) {
		core.WriteError(w, 400, "jadwal tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	act := "off"
	if *in.Enabled {
		act = "on"
	}
	args := []string{"update", "auto", act, "--mode", in.Mode, "--every", in.Every, "--day", in.Day, "--time", in.Time, "--json"}
	ok := autoReply(a, w, args, a.Timeout)
	detail := strings.Join([]string{act, in.Mode, in.Every, in.Day, in.Time}, " ")
	a.Store.Audit(ss.User, "update_auto", detail+" -> "+map[bool]string{true: "ok", false: "gagal"}[ok], a.ClientIP(r), a.Now())
}

// AutoAck: the owner has seen the failure; automatic installs are allowed again from the next scheduled run on.
func AutoAck(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	if autoReply(a, w, []string{"update", "auto", "ack", "--json"}, a.Timeout) {
		a.Store.Audit(ss.User, "update_auto_ack", "", a.ClientIP(r), a.Now())
	}
}

// AuditDetail: summary of one run for the audit log.
func (r *AutoRun) AuditDetail() string {
	d := "#" + strconv.FormatInt(r.ID, 10) + " dipasang " + strconv.Itoa(len(r.Installed)) + ", dilewati " + strconv.Itoa(len(r.Skipped))
	for _, i := range r.Installed {
		d += "; " + i.Name + " " + i.From + " -> " + i.To
	}
	if r.Failed != nil {
		d += "; gagal: " + r.Failed.Name
	}
	return d + " -> " + r.Result
}
