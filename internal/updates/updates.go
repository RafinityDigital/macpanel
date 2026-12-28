package updates

import (
	"encoding/json"
	"net/http"
	"regexp"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// UpdateRow: one available update. Kind separates the tabs in the panel (runtime, service, app, tool, lib, panel).
type UpdateRow struct {
	Kind       string `json:"kind"`
	Source     string `json:"source"`
	Name       string `json:"name"`
	From       string `json:"from"`
	To         string `json:"to"`
	Pinned     bool   `json:"pinned"`
	Major      bool   `json:"major"`
	Upgradable bool   `json:"upgradable"`
	Target     string `json:"target"`
	Note       string `json:"note"`
	Behind     int    `json:"behind,omitempty"`
	// UsedBy: installed formulae that use this package directly (shown as "used by").
	UsedBy []string `json:"used_by,omitempty"`
	// PinnedDependents: pinned formulae that link this library; WithPinned are upgraded along with it (unpin -> upgrade -> pin); BlockedBy causes the library
	// to be skipped (no rebuilt version yet).
	PinnedDependents []string `json:"pinned_dependents,omitempty"`
	WithPinned       []string `json:"with_pinned,omitempty"`
	BlockedBy        []string `json:"blocked_by,omitempty"`
	// Skip: the reason a library is left out of "update all" (major, pinned, blocked).
	Skip string `json:"skip,omitempty"`
	// BlockedLibs + BlockedBy: upgrading this row would also raise a library that is held back by a pin, so it is not offered. Needs: packages that must be
	// updated first.
	BlockedLibs []string `json:"blocked_libs,omitempty"`
	Needs       []string `json:"needs,omitempty"`
	// Auto: automatic updates will install it; AutoReason + AutoNames: the reason when not.
	Auto       bool     `json:"auto"`
	AutoReason string   `json:"auto_reason,omitempty"`
	AutoNames  []string `json:"auto_names,omitempty"`
	// Homepage: link to the release notes (only http/https). ActionPage: the panel page for a major version (runtime, database, aplikasi).
	Homepage   string `json:"homepage,omitempty"`
	ActionPage string `json:"action_page,omitempty"`
}

// Check: the result of `lab update check --json`, already filtered.
type Check struct {
	Items  []UpdateRow
	Pins   []string
	Errors []string
	Panel  string // MacPanel version that was compared with the latest one, "" when that was not possible
	MacOS  *MacOS // nil when macOS has not said anything yet
}

// MacOS: the updates that macOS itself found. The panel only shows them; installing is done in System Settings.
type MacOS struct {
	Version string        `json:"version"`
	Updates []MacOSUpdate `json:"updates"`
	Checked int64         `json:"checked"`
}

// MacOSUpdate: one of them, for example macOS 27.3.1 or the Command Line Tools.
type MacOSUpdate struct {
	Name    string `json:"name"`
	Version string `json:"version"`
}

var (
	macNameRE = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9 .()+-]{0,59}$`)
	macVerRE  = regexp.MustCompile(`^[0-9]{1,3}(\.[0-9]{1,3}){0,3}$`)
)

func cleanMacOS(m *MacOS) *MacOS {
	if m == nil || !macVerRE.MatchString(m.Version) {
		return nil
	}
	out := &MacOS{Version: m.Version, Updates: []MacOSUpdate{}, Checked: max(m.Checked, 0)}
	for _, u := range m.Updates {
		if macNameRE.MatchString(u.Name) && macVerRE.MatchString(u.Version) && len(out.Updates) < maxList {
			out.Updates = append(out.Updates, u)
		}
	}
	return out
}

var (
	kindOK     = map[string]bool{"runtime": true, "service": true, "app": true, "tool": true, "lib": true, "panel": true, "newver": true}
	sourceOK   = map[string]bool{"homebrew": true, "mise": true, "npm": true, "git": true, "docker": true}
	targetRE   = regexp.MustCompile(`^(newver:mise:[a-z]{1,20}@[0-9]+(\.[0-9]+){0,2}|newver:php:[0-9]\.[0-9]{1,2}|mise:[a-z]{1,20}|npm:[a-z0-9][a-z0-9._-]{0,59}|docker:[a-z0-9][a-z0-9-]{0,29}|panel|[a-z0-9][a-z0-9@._+-]{0,59})$`)
	newverMise = regexp.MustCompile(`^newver:mise:([a-z]{1,20})@[0-9]+(\.[0-9]+){0,2}$`)
	newverPHP  = regexp.MustCompile(`^newver:php:([0-9]\.[0-9]{1,2})$`)
	npmRE      = regexp.MustCompile(`^[a-z0-9][a-z0-9._-]{0,59}$`)
	dockerRE   = regexp.MustCompile(`^docker:[a-z0-9][a-z0-9-]{0,29}$`) // same as ID_RE in cli/labcli/dockerapps.py
	verRE      = regexp.MustCompile(`^[A-Za-z0-9._+~-]{1,40}$`)
	// homeRE: only http(s) with a simple host and path; the UI shows it as a link, so other schemes (javascript:) are dropped.
	homeRE  = regexp.MustCompile(`^https?://[A-Za-z0-9.-]{1,100}(/[A-Za-z0-9._~%/+:@!$&'()*,;=?#-]{0,200})?$`)
	skipOK  = map[string]bool{"": true, "major": true, "pinned": true, "blocked": true, "needs": true}
	pageOK  = map[string]bool{"": true, "runtime": true, "database": true, "aplikasi": true}
	maxList = 20
)

// names filters a list of formula names: names in an invalid format are dropped, at most maxList.
func names(in []string) []string {
	var out []string
	for _, n := range in {
		if formulaRE.MatchString(n) && len(out) < maxList {
			out = append(out, n)
		}
	}
	return out
}

// ParseCheck reads the output of `lab update check --json`. Rows in an unknown format are dropped, not trusted: the panel passes Target to `lab update apply`,
// so only a valid format may get through.
func ParseCheck(out string) (Check, error) {
	var raw struct {
		Items  []UpdateRow `json:"items"`
		Pins   []string    `json:"pins"`
		Errors []string    `json:"errors"`
		Panel  string      `json:"panel"`
		MacOS  *MacOS      `json:"macos"`
	}
	if err := json.Unmarshal([]byte(out), &raw); err != nil {
		return Check{}, err
	}
	c := Check{Items: []UpdateRow{}, Pins: []string{}, Errors: []string{}}
	for _, r := range raw.Items {
		if !kindOK[r.Kind] || !sourceOK[r.Source] || !targetRE.MatchString(r.Target) || !verRE.MatchString(r.From) || !verRE.MatchString(r.To) || r.Name == "" || len(r.Name) > 60 {
			continue
		}
		if len(r.Note) > 12 {
			r.Note = ""
		}
		r.UsedBy, r.PinnedDependents, r.WithPinned, r.BlockedBy = names(r.UsedBy), names(r.PinnedDependents), names(r.WithPinned), names(r.BlockedBy)
		r.BlockedLibs, r.Needs = names(r.BlockedLibs), names(r.Needs)
		r.Auto, r.AutoReason, r.AutoNames = autoVerdict(r)
		if !skipOK[r.Skip] {
			r.Skip = "blocked"
		}
		if !homeRE.MatchString(r.Homepage) {
			r.Homepage = ""
		}
		if !pageOK[r.ActionPage] {
			r.ActionPage = ""
		}
		c.Items = append(c.Items, r)
	}
	for _, p := range raw.Pins {
		if formulaRE.MatchString(p) {
			c.Pins = append(c.Pins, p)
		}
	}
	for _, e := range raw.Errors {
		if len(e) <= 60 {
			c.Errors = append(c.Errors, e)
		}
	}
	if verRE.MatchString(raw.Panel) {
		c.Panel = raw.Panel
	}
	c.MacOS = cleanMacOS(raw.MacOS)
	return c, nil
}

var formulaRE = regexp.MustCompile(`^[a-z0-9][a-z0-9@._+-]{0,59}$`)

// CheckTTL: how long the result of an update check is reused. A check needs the network (brew, npm) and several seconds, while the list of updates rarely
// changes within minutes. ?fresh=1 (the Check again button) always checks again.
const CheckTTL = 30 * time.Minute

// failedCheckTTL: a result with some sources that could not be read is only reused for a short time.
// Waiting: how many updates can be installed now. False = that could not be read.
func Waiting(a *core.App) (int, bool) {
	res := a.RunLabTimeout([]string{"update", "check", "--json"}, "", a.Timeout)
	c, err := ParseCheck(res.Out)
	if res.Code != 0 || err != nil {
		return 0, false
	}
	n := 0
	for _, x := range c.Items {
		if x.Upgradable && !x.Pinned {
			n++
		}
	}
	return n, true
}

const failedCheckTTL = 2 * time.Minute

type checkCache struct {
	mu   sync.Mutex
	body map[string]any
	at   time.Time
	gen  int // goes up with every ForgetCheck; a read that started before that must not be stored
}

// put stores the result of a read that started in generation gen; it is dropped when packages changed during the read.
func (c *checkCache) put(gen int, body map[string]any, at time.Time) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.gen == gen {
		c.body, c.at = body, at
	}
}

// ForgetCheck drops the stored result (called when an update/pin is run).
func ForgetCheck(a *core.App) {
	for _, k := range []string{"updates-check", "updates-inventory"} {
		c := core.Local[checkCache](a, k)
		c.mu.Lock()
		c.body = nil
		c.gen++
		c.mu.Unlock()
	}
}

func UpdatesCheck(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	cc := core.Local[checkCache](a, "updates-check")
	fresh := r.URL.Query().Get("fresh") == "1"
	cc.mu.Lock()
	if !fresh && cc.body != nil && a.Now().Sub(cc.at) < CheckTTL {
		body := cc.body
		cc.mu.Unlock()
		core.WriteJSON(w, 200, body)
		return
	}
	gen := cc.gen
	cc.mu.Unlock()
	res := a.RunLabTimeout([]string{"update", "check", "--json"}, "", a.Timeout)
	if res.Code != 0 {
		core.WriteError(w, 502, "gagal memeriksa pembaruan")
		return
	}
	c, err := ParseCheck(res.Out)
	if err != nil {
		core.WriteError(w, 502, "keluaran lab update check bukan JSON")
		return
	}
	noteNews(a, c)
	body := map[string]any{"updates": c.Items, "pins": c.Pins, "errors": c.Errors, "panel": c.Panel, "macos": c.MacOS, "checked": a.Now().Unix()}
	at := a.Now()
	if len(c.Errors) > 0 { // some sources failed (the network dropped for a moment): do not show this for half an hour
		at = at.Add(failedCheckTTL - CheckTTL)
	}
	cc.put(gen, body, at)
	core.WriteJSON(w, 200, body)
}

// validTarget checks an update target (same format as in lab). Returns the error message for the client, "" when valid.
func validTarget(t string) string {
	switch {
	case t == "panel", t == "lib:all":
	case strings.HasPrefix(t, "newver:"):
		if m := newverMise.FindStringSubmatch(t); m != nil {
			if !core.RuntimeTools[m[1]] {
				return "tool mise tidak dikenal"
			}
		} else if m := newverPHP.FindStringSubmatch(t); m == nil || !core.ValidPHP(m[1]) {
			return "target versi baru tidak valid"
		}
	case strings.HasPrefix(t, "npm:"):
		if !npmRE.MatchString(strings.TrimPrefix(t, "npm:")) {
			return "nama aplikasi npm tidak valid"
		}
	case strings.HasPrefix(t, "docker:"):
		if !dockerRE.MatchString(t) {
			return "nama aplikasi Docker tidak valid"
		}
	case strings.HasPrefix(t, "mise:"):
		if !core.RuntimeTools[strings.TrimPrefix(t, "mise:")] {
			return "tool mise tidak dikenal"
		}
	case !formulaRE.MatchString(t):
		return "nama formula tidak valid"
	}
	return ""
}

// majorAllowed: allow_major only for npm and Docker apps (data rollback) and a single formula. lab limits it further to CLI tools and to dependency libraries that are
// skipped only because of a major version (not pinned, not blocked by a pinned dependent).
func majorAllowed(t string) bool {
	return strings.HasPrefix(t, "npm:") || strings.HasPrefix(t, "docker:") || (formulaRE.MatchString(t) && !strings.Contains(t, ":") && t != "panel")
}

type applyGuard struct{ mu sync.Mutex }

func UpdatesApply(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Target, Confirm string
		AllowPinned     bool `json:"allow_pinned"`
		// AllowMajor: npm apps (the CLI backs up the data and rolls back), Homebrew CLI tools, or libraries that are skipped because of a major version (the
		// CLI refuses other kinds).
		AllowMajor bool `json:"allow_major"`
		// NoBackup: explicit consent to run without a backup while the backup disk is not mounted. lab still refuses when the plan touches a database.
		NoBackup bool `json:"no_backup"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	t := in.Target
	if msg := validTarget(t); msg != "" {
		core.WriteError(w, 400, msg)
		return
	}
	if in.AllowMajor && !majorAllowed(t) {
		core.WriteError(w, 400, "upgrade versi mayor hanya untuk aplikasi npm, aplikasi Docker, alat CLI, dan pustaka yang dilewati karena versi mayor")
		return
	}
	if in.NoBackup && (t == "panel" || strings.HasPrefix(t, "npm:") || strings.HasPrefix(t, "docker:") || strings.HasPrefix(t, "mise:") || strings.HasPrefix(t, "newver:mise:")) {
		core.WriteError(w, 400, "persetujuan tanpa backup hanya untuk paket Homebrew")
		return
	}
	if in.Confirm != t {
		core.WriteError(w, 400, "ketik ulang nama target untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"update", "apply", t}
	if in.NoBackup {
		args = append(args, "--no-backup")
	}
	if in.AllowPinned {
		args = append(args, "--allow-pinned")
	}
	if in.AllowMajor {
		args = append(args, "--allow-major")
	}
	// Two clicks (or two tabs) must not queue the same target: the check and the registration of the job happen under one lock.
	g := core.Local[applyGuard](a, "updates-apply")
	g.mu.Lock()
	defer g.mu.Unlock()
	for _, j := range a.Store.ActiveJobs() {
		if t == "panel" { // the panel restarts, which would cut that job off
			core.WriteError(w, 409, "ada pekerjaan yang sedang berjalan; perbarui MacPanel setelah selesai")
			return
		}
		if j.Action == "update_apply "+t {
			core.WriteError(w, 409, "pembaruan "+t+" sudah antre atau sedang berjalan")
			return
		}
	}
	ForgetCheck(a)
	core.RespondAsync(w, a.StartAsyncThen(ss, a.ClientIP(r), "update_apply", t, args, "", func() { ForgetCheck(a) }))
}

// PlanRow: one package in the plan.
type PlanRow struct {
	Name string `json:"name"`
	From string `json:"from"`
	To   string `json:"to"`
}

// SkipRow: a skipped library and the reason for it.
type SkipRow struct {
	Name      string   `json:"name"`
	Reason    string   `json:"reason"`
	BlockedBy []string `json:"blocked_by"`
	UsedBy    []string `json:"used_by"`
	// BlockedLibs: libraries on hold that would be raised along with it; Needs: packages that must be updated first.
	BlockedLibs []string `json:"blocked_libs,omitempty"`
	Needs       []string `json:"needs,omitempty"`
}

// PlanBackup: whether a backup can be made before this update. Loc = name of the backup disk ("" = internal disk).
type PlanBackup struct {
	OK   bool   `json:"ok"`
	Loc  string `json:"loc"`
	Last int64  `json:"last"`
}

// Plan: the result of `lab update plan <target> --json`, already filtered.
type Plan struct {
	Target     string    `json:"target"`
	Requested  []PlanRow `json:"requested"`
	Dependents []PlanRow `json:"dependents"`
	Pinned     []PlanRow `json:"pinned"`
	Restart    []string  `json:"restart"`
	Skipped    []SkipRow `json:"skipped"`
	Notes      []string  `json:"notes"`
	// Databases: the databases the plan touches (refused without a backup). Backup nil = this flow does not use a full backup.
	Databases []string    `json:"databases"`
	Backup    *PlanBackup `json:"backup,omitempty"`
}

var noteRE = regexp.MustCompile(`^[a-z-]{1,24}(:[a-z0-9@._+,-]{1,200})?$`)

func planRows(in []PlanRow) []PlanRow {
	out := []PlanRow{}
	for _, r := range in {
		if formulaRE.MatchString(r.Name) && (r.From == "" || verRE.MatchString(r.From)) && (r.To == "" || verRE.MatchString(r.To)) && len(out) < 200 {
			out = append(out, r)
		}
	}
	return out
}

// ParsePlan reads the output of `lab update plan --json`. Names and versions in an unknown format are dropped.
func ParsePlan(out string) (Plan, error) {
	var raw Plan
	if err := json.Unmarshal([]byte(out), &raw); err != nil {
		return Plan{}, err
	}
	p := Plan{Target: raw.Target, Requested: planRows(raw.Requested), Dependents: planRows(raw.Dependents), Pinned: planRows(raw.Pinned), Restart: []string{}, Skipped: []SkipRow{}, Notes: []string{}, Databases: append([]string{}, names(raw.Databases)...)}
	if raw.Backup != nil {
		p.Backup = &PlanBackup{OK: raw.Backup.OK, Loc: store.Clean(raw.Backup.Loc, 80), Last: raw.Backup.Last}
	}
	for _, n := range raw.Restart {
		if formulaRE.MatchString(n) {
			p.Restart = append(p.Restart, n)
		}
	}
	for _, s := range raw.Skipped {
		if formulaRE.MatchString(s.Name) && skipOK[s.Reason] && s.Reason != "" {
			p.Skipped = append(p.Skipped, SkipRow{Name: s.Name, Reason: s.Reason, BlockedBy: append([]string{}, names(s.BlockedBy)...), UsedBy: append([]string{}, names(s.UsedBy)...), BlockedLibs: names(s.BlockedLibs), Needs: names(s.Needs)})
		}
	}
	for _, n := range raw.Notes {
		if noteRE.MatchString(n) {
			p.Notes = append(p.Notes, n)
		}
	}
	return p, nil
}

// UpdatesPlan: the full plan before the confirmation (read-only): what was requested, dependents that Homebrew updates along with it, pins that are lifted
// temporarily, skipped libraries, and services that will be restarted.
func UpdatesPlan(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	t := r.URL.Query().Get("target")
	if msg := validTarget(t); msg != "" {
		core.WriteError(w, 400, msg)
		return
	}
	res := a.RunLabTimeout([]string{"update", "plan", t, "--json"}, "", a.Timeout)
	if res.Code != 0 {
		core.WriteError(w, 422, labError(res, "gagal menyusun rencana"))
		return
	}
	p, err := ParsePlan(res.Out)
	if err != nil {
		core.WriteError(w, 502, "keluaran lab update plan bukan JSON")
		return
	}
	p.Target = t
	core.WriteJSON(w, 200, p)
}

// InvRow: satu paket Homebrew terpasang (tab Sistem > Paket).
type InvRow struct {
	Name      string   `json:"name"`
	Version   string   `json:"version"`
	Kind      string   `json:"kind"`
	Service   bool     `json:"service"`
	Cask      bool     `json:"cask"`
	Pinned    bool     `json:"pinned"`
	OnRequest bool     `json:"on_request"`
	UsedBy    []string `json:"used_by"`
	UsedByN   int      `json:"used_by_count"`
	Outdated  bool     `json:"outdated"`
	Latest    string   `json:"latest"`
	Desc      string   `json:"desc"`
	Homepage  string   `json:"homepage,omitempty"`
	// Action fields (lab pkg): Removable = the Remove button; Block = why it is locked; ProtectedReason = used by MacPanel (padlock); AppID = catalog id of the
	// Apps page (Manage link). Lab repeats every check when it runs.
	Removable       bool   `json:"removable"`
	Block           string `json:"block,omitempty"`
	ProtectedReason string `json:"protected_reason,omitempty"`
	AppID           string `json:"app_id,omitempty"`
}

var invKindOK = map[string]bool{"app": true, "runtime": true, "tool": true, "lib": true}

// ParseInventory reads the output of `lab update inventory --json`; rows with an invalid name/version/kind are dropped.
func ParseInventory(out string) ([]InvRow, error) {
	var raw struct {
		Items []InvRow `json:"items"`
	}
	if err := json.Unmarshal([]byte(out), &raw); err != nil {
		return nil, err
	}
	rows := []InvRow{}
	for _, r := range raw.Items {
		if !formulaRE.MatchString(r.Name) || !invKindOK[r.Kind] || (r.Version != "" && !verRE.MatchString(r.Version)) {
			continue
		}
		if r.Latest != "" && !verRE.MatchString(r.Latest) {
			r.Latest = ""
		}
		if !homeRE.MatchString(r.Homepage) {
			r.Homepage = ""
		}
		if len(r.Desc) > 160 {
			r.Desc = r.Desc[:160]
		}
		r.UsedBy = append([]string{}, names(r.UsedBy)...)
		sanitizeInv(&r)
		rows = append(rows, r)
	}
	return rows, nil
}

// ParseInventoryOrphans: names of the libraries that brew autoremove would remove (key "autoremove" in the inventory output), at most 200.
func ParseInventoryOrphans(out string) []string {
	var raw struct {
		Autoremove []string `json:"autoremove"`
	}
	res := []string{}
	if json.Unmarshal([]byte(out), &raw) != nil {
		return res
	}
	for _, n := range raw.Autoremove {
		if fullNameRE.MatchString(n) && len(res) < 200 {
			res = append(res, n)
		}
	}
	return res
}

// UpdatesInventory: all installed Homebrew packages (read-only), kept for CheckTTL like the update check; ?fresh=1 reads again.
func UpdatesInventory(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	cc := core.Local[checkCache](a, "updates-inventory")
	fresh := r.URL.Query().Get("fresh") == "1"
	cc.mu.Lock()
	if !fresh && cc.body != nil && a.Now().Sub(cc.at) < CheckTTL {
		body := cc.body
		cc.mu.Unlock()
		core.WriteJSON(w, 200, body)
		return
	}
	gen := cc.gen
	cc.mu.Unlock()
	res := a.RunLabTimeout([]string{"update", "inventory", "--json"}, "", a.Timeout)
	if res.Code != 0 {
		core.WriteError(w, 502, "gagal membaca paket terpasang")
		return
	}
	rows, err := ParseInventory(res.Out)
	if err != nil {
		core.WriteError(w, 502, "keluaran lab update inventory bukan JSON")
		return
	}
	body := map[string]any{"items": rows, "checked": a.Now().Unix(), "autoremove": ParseInventoryOrphans(res.Out)}
	cc.put(gen, body, a.Now())
	core.WriteJSON(w, 200, body)
}

// UpdatesPin: pin or unpin a Homebrew formula (a pinned one is left out of brew upgrade). For tools that only have one version (e.g. composer), so that a new
// major series does not come along.
func UpdatesPin(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Name string `json:"name"`
		Pin  bool   `json:"pin"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !formulaRE.MatchString(in.Name) {
		core.WriteError(w, 400, "nama formula tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"update", "pin", in.Name}
	if !in.Pin {
		args = append(args, "--off")
	}
	ForgetCheck(a)
	core.RespondAsync(w, a.StartAsyncThen(ss, a.ClientIP(r), "update_pin", in.Name, args, "", func() { ForgetCheck(a) }))
}
