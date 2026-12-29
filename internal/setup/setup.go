// Package setup reports the state of the MacPanel installation (the "Start here" card and the "Installation health" page) and installs Redis and mise.
// All of it calls `macpanel setup`; database engines are installed through internal/databases with the same command.
package setup

import (
	"net/http"
	"regexp"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// checkTTL: a result is reused for this long, and dropped earlier once an action changes something (MutGen). ?fresh=1 = Check again.
const checkTTL = 60 * time.Second

// hiddenKey: the "Start here" card is closed. It applies to the whole panel, not to one account: what is left on the list belongs to this Mac, not to a person.
const hiddenKey = "setup_card_hidden"

type row struct {
	ID    string `json:"id"`
	Level string `json:"level"` // must = the panel does not work without it, todo = to be done, opt = only if you use it
	OK    bool   `json:"ok"`
	What  string `json:"what"`
	Next  string `json:"next"` // a Terminal command
	Why   string `json:"why"`
}

type result struct {
	rows []row
	at   time.Time
	gen  uint64
}

type cache struct {
	mu     sync.Mutex
	byLang map[string]result
}

func lang(l string) string {
	if l == "en" {
		return "en"
	}
	return "id"
}

func hidden(a *core.App) bool { return a.Store.Setting(hiddenKey, "") == "1" }

var idRE = regexp.MustCompile(`^[a-z0-9_-]{1,32}$`)

// check runs `macpanel setup check`. Exit code 1 with valid JSON means a required part is failing, not that the check itself failed.
func check(a *core.App, l string) ([]row, bool) {
	res := a.RunLab([]string{"setup", "check", "--json", "--lang", l}, "")
	var in struct {
		Checks []row `json:"checks"`
	}
	if res.TimedOut || res.Code > 1 || !core.ParseLabJSON(res.Out, &in) {
		return nil, false
	}
	rows := []row{}
	for _, r := range in.Checks {
		if idRE.MatchString(r.ID) && (r.Level == "must" || r.Level == "todo" || r.Level == "opt") {
			rows = append(rows, r)
		}
	}
	return rows, len(rows) > 0
}

func finished(rows []row) bool {
	for _, r := range rows {
		if !r.OK && r.Level != "opt" {
			return false
		}
	}
	return true
}

// Check: GET /api/setup/check?lang=&fresh=1&card=1. Only reads the state of the Mac. card=1 = the card on the Overview: once closed, lab does not have to run.
func Check(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	q := r.URL.Query()
	if q.Get("card") == "1" && hidden(a) {
		core.WriteJSON(w, 200, map[string]any{"checks": []row{}, "checked": 0, "now": a.Now().Unix(), "hidden": true})
		return
	}
	l, c := lang(q.Get("lang")), core.Local[cache](a, "setup-check")
	gen, now := a.MutGen.Load(), a.Now()
	c.mu.Lock()
	got, ok := c.byLang[l]
	c.mu.Unlock()
	if !ok || q.Get("fresh") == "1" || got.gen != gen || now.Sub(got.at) >= checkTTL || now.Before(got.at) {
		rows, ok := check(a, l)
		if !ok {
			core.WriteError(w, 502, "gagal memeriksa pemasangan")
			return
		}
		got = result{rows: rows, at: a.Now(), gen: gen}
		c.mu.Lock()
		if c.byLang == nil {
			c.byLang = map[string]result{}
		}
		c.byLang[l] = got
		c.mu.Unlock()
	}
	if finished(got.rows) && !hidden(a) {
		// Once everything has been done, the first steps are over for good. Otherwise the card comes back on an old Mac whenever Tailscale is off or a VPN takes over DNS.
		_ = a.Store.SetSetting(hiddenKey, "1")
	}
	core.WriteJSON(w, 200, map[string]any{"checks": got.rows, "checked": got.at.Unix(), "now": a.Now().Unix(), "hidden": hidden(a)})
}

// Card: POST /api/setup/card {hidden}. Closes the "Start here" card, or shows it again from the Installation health page.
func Card(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Hidden bool `json:"hidden"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	v, detail := "", "tampil"
	if in.Hidden {
		v, detail = "1", "tutup"
	}
	if err := a.Store.SetSetting(hiddenKey, v); err != nil {
		core.WriteError(w, 500, "gagal menyimpan pengaturan")
		return
	}
	a.Store.Audit(ss.User, "setup_card", detail, a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"hidden": in.Hidden})
}

// parts: what `macpanel setup` can install. The ones with a name (used in the log and the history) are installed here; database engines in internal/databases.
var parts = map[string]string{"mariadb": "", "mysql": "", "pgsql": "", "redis": "Redis", "mise": "mise"}

// planWait: three read-only brew commands, each limited to 30 seconds by lab.
const planWait = 110 * time.Second

// Plan: GET /api/setup/plan/{part}?lang=. What to know before installing: download size, disk space, port, and what is in the way. Read-only.
func Plan(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	part := r.PathValue("part")
	if _, ok := parts[part]; !ok {
		core.WriteError(w, 404, "bagian ini tidak bisa dipasang dari panel")
		return
	}
	core.LabJSON(a, w, []string{"setup", "plan", part, "--json", "--lang", lang(r.URL.Query().Get("lang"))}, planWait, "gagal membaca rencana pemasangan")
}

// Install: POST /api/setup/{part}/install for Redis and mise. Running it again after a failure continues from there.
func Install(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	part := r.PathValue("part")
	name := parts[part]
	if name == "" {
		core.WriteError(w, 404, "bagian ini tidak bisa dipasang dari panel")
		return
	}
	var in struct {
		Lang string `json:"lang"`
	}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsyncLimit(ss, a.ClientIP(r), "setup_install", name, []string{"setup", part, "--lang", lang(in.Lang)}, "", core.InstallLimit))
}
