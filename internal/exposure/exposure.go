// Package exposure: services that listen outside loopback and can be reached from the home network. The data comes from `macpanel sys exposure` (lsof + TCP
// connections to the LAN IP) and is validated again here. A finding appears only when the same service is seen open in several samples in a row: a service that
// has just come up must not cause panic right away, but one that has been open for hours must show (the case of Mailpit, which was open to the LAN unnoticed).
//
// Known limit: lsof only sees the processes of this user. Services of root (SSH, Screen Sharing) are found through the connection to the LAN IP and reported as
// "process not visible", with a name guessed from the port number.
package exposure

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

const (
	SampleEvery    = 5 * time.Minute
	StaleAfter     = 3 * SampleEvery
	ConfirmSamples = 2
	MaxAllow       = 100
	maxListeners   = 200
	allowKey       = "exposure_allow"
)

// DefaultAllow: the default exceptions. nginx opens 80/443 on all interfaces but rejects (403) whatever does not come from the tailnet. "?:22" and "?:5900" are
// SSH and Screen Sharing (owned by root, process name not visible); they are left open on purpose (only key login / macOS login, and useful over Tailscale).
var DefaultAllow = []string{"nginx:80", "nginx:443", "?:22", "?:5900"}

// Ports of services that store data or show what runs here (the panel, its webhook, Netdata): being open to the LAN counts as severe, not just as a warning.
var sensitive = map[int]bool{3306: true, 3307: true, 5432: true, 6379: true, 11211: true, 27017: true, 9100: true, 9101: true, 19999: true}

var entryRE = regexp.MustCompile(`^([a-z0-9._-]{1,40}|\?):([0-9]{1,5})$`)

type Listener struct {
	Proc         string `json:"proc"`
	PID          *int   `json:"pid"`
	Port         int    `json:"port"`
	Bind         string `json:"bind"`
	Scope        string `json:"scope"` // loopback | tailnet | all | lan
	System       bool   `json:"system"`
	LanReachable *bool  `json:"lan_reachable"`
	Service      string `json:"service"`
	Hidden       bool   `json:"hidden"`
	// PFGuarded: a pf rule (in the panel's own anchor file) blocks this port. A connection test from the machine itself goes through lo0 and cannot prove that
	// the block is active, so this is not a finding; status "guarded".
	PFGuarded bool `json:"pf_guarded"`
}

type Snapshot struct {
	At        int64      `json:"at"`
	LanIP     *string    `json:"lan_ip"`
	Listeners []Listener `json:"listeners"`
	Errors    []string   `json:"errors"`
}

var scopes = map[string]bool{"loopback": true, "tailnet": true, "all": true, "lan": true}

// Sanitize drops impossible values and limits text from the outside process.
func (s *Snapshot) Sanitize() {
	if s.LanIP != nil {
		v := store.Clean(*s.LanIP, 45)
		s.LanIP = &v
	}
	out := make([]Listener, 0, len(s.Listeners))
	for _, l := range s.Listeners {
		if l.Port < 1 || l.Port > 65535 {
			continue
		}
		l.Proc = store.Clean(l.Proc, 60)
		if l.Proc == "" {
			l.Proc = "?"
		}
		l.Bind = store.Clean(l.Bind, 60)
		l.Service = store.Clean(l.Service, 30)
		if !scopes[l.Scope] {
			l.Scope = "lan" // unknown: treat it with care, not as loopback
		}
		out = append(out, l)
		if len(out) >= maxListeners {
			break
		}
	}
	s.Listeners = out
	if s.Errors == nil {
		s.Errors = []string{}
	}
	for i := range s.Errors {
		s.Errors[i] = store.Clean(s.Errors[i], 150)
	}
}

var notKeyRE = regexp.MustCompile(`[^a-z0-9._-]+`)

// Key: "process:port" ("?" when the process is not visible). Always passes ValidEntry: a name can contain spaces or other letters ("Plex Media Server"), and an
// alert that cannot be marked as intended would never go away.
func Key(l Listener) string {
	p := strings.ToLower(l.Proc)
	if l.Hidden || p == "" || p == "?" {
		return "?:" + strconv.Itoa(l.Port)
	}
	p = notKeyRE.ReplaceAllString(p, "_")
	return p[:min(len(p), 40)] + ":" + strconv.Itoa(l.Port)
}

// Exposed: listens outside loopback/tailnet, does not belong to the Apple system, and a connection from the LAN is proven to work.
func Exposed(l Listener) bool {
	return (l.Scope == "all" || l.Scope == "lan") && !l.System && !l.PFGuarded && l.LanReachable != nil && *l.LanReachable
}

// Status satu pendengar: loopback | tailnet | system | guarded | blocked | unknown | allowed | flagged.
func Status(l Listener, allow map[string]bool) string {
	switch {
	case l.Scope == "loopback":
		return "loopback"
	case l.Scope == "tailnet":
		return "tailnet"
	case l.System:
		return "system"
	case l.PFGuarded:
		return "guarded"
	case l.LanReachable == nil:
		return "unknown"
	case !*l.LanReachable:
		return "blocked"
	case allow[Key(l)]:
		return "allowed"
	}
	return "flagged"
}

// ValidEntry checks "process:port".
func ValidEntry(s string) bool {
	m := entryRE.FindStringSubmatch(s)
	if m == nil {
		return false
	}
	n, _ := strconv.Atoi(m[2])
	return n >= 1 && n <= 65535
}

// Allowed reads the stored allow list. Broken content or an invalid empty value falls back to the defaults; a list that was emptied ON PURPOSE ("[]") is
// respected, so the defaults do not come back unasked.
func Allowed(a *core.App) []string {
	raw := a.Store.Setting(allowKey, "")
	if raw == "" {
		return append([]string{}, DefaultAllow...)
	}
	var l []string
	if json.Unmarshal([]byte(raw), &l) != nil {
		return append([]string{}, DefaultAllow...)
	}
	out := []string{}
	seen := map[string]bool{}
	for _, e := range l {
		if ValidEntry(e) && !seen[e] {
			seen[e] = true
			out = append(out, e)
		}
	}
	return out
}

func allowSet(l []string) map[string]bool {
	m := map[string]bool{}
	for _, e := range l {
		m[e] = true
	}
	return m
}

type state struct {
	mu     sync.Mutex
	snap   *Snapshot
	counts map[string]int // samples in a row in which the key was seen as Exposed (before the allow list)
	fetch  func() (Snapshot, error)
}

func st(a *core.App) *state { return core.Local[state](a, "exposure") }

// SetFetch replaces the data source (tests).
func SetFetch(a *core.App, f func() (Snapshot, error)) {
	x := st(a)
	x.mu.Lock()
	x.fetch = f
	x.mu.Unlock()
}

func fetchLab(a *core.App) (Snapshot, error) {
	var s Snapshot
	res := a.RunLabTimeout([]string{"sys", "exposure"}, "", 40*time.Second)
	if res.Code != 0 || res.TimedOut {
		return s, errors.New("pemeriksaan port yang terbuka gagal")
	}
	if err := json.Unmarshal([]byte(res.Out), &s); err != nil {
		return s, errors.New("hasil pemeriksaan port yang terbuka tidak terbaca")
	}
	return s, nil
}

// Sample takes one sample. A failure to take one does NOT change the counts: not being able to measure does not mean that it is safe now.
func Sample(a *core.App, now time.Time) {
	x := st(a)
	x.mu.Lock()
	f := x.fetch
	x.mu.Unlock()
	if f == nil {
		f = func() (Snapshot, error) { return fetchLab(a) }
	}
	s, err := f()
	if err != nil {
		return
	}
	s.At = now.Unix()
	s.Sanitize()
	cur := map[string]bool{}
	for _, l := range s.Listeners {
		if Exposed(l) {
			cur[Key(l)] = true
		}
	}
	x.mu.Lock()
	defer x.mu.Unlock()
	x.snap = &s
	next := map[string]int{}
	for k := range cur {
		next[k] = x.counts[k] + 1
	}
	x.counts = next
}

func Run(ctx context.Context, a *core.App) {
	Sample(a, a.Now())
	tk := time.NewTicker(SampleEvery)
	defer tk.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case now := <-tk.C:
			Sample(a, now)
		}
	}
}

// Finding: a derived alert (overview turns it into an Alert).
// Code + Args: a stable translation key for the UI (Title/Detail stay in Indonesian, as the fallback and for notifications).
type Finding struct {
	ID, Level, Title, Detail string
	Code                     string
	Args                     map[string]any
}

type Inputs struct {
	Snap   *Snapshot
	Stale  bool
	Counts map[string]int
	Allow  []string
	Now    time.Time
}

func InputsNow(a *core.App) Inputs {
	now := a.Now()
	x := st(a)
	x.mu.Lock()
	var snap *Snapshot
	if x.snap != nil {
		c := *x.snap
		snap = &c
	}
	counts := map[string]int{}
	for k, v := range x.counts {
		counts[k] = v
	}
	x.mu.Unlock()
	in := Inputs{Snap: snap, Counts: counts, Allow: Allowed(a), Now: now}
	in.Stale = snap != nil && now.Unix()-snap.At > int64(StaleAfter.Seconds())
	return in
}

// Findings is pure (no I/O).
func Findings(in Inputs) []Finding {
	out := []Finding{}
	if in.Snap == nil {
		return out
	}
	if in.Stale {
		return append(out, Finding{"exposure-stale", "warn", "Pemeriksaan paparan layanan berhenti", fmt.Sprintf("sampel terakhir %d menit lalu", (in.Now.Unix()-in.Snap.At)/60), "exposure.stale", map[string]any{"n": (in.Now.Unix() - in.Snap.At) / 60}})
	}
	allow := allowSet(in.Allow)
	seen := map[string]bool{}
	for _, l := range in.Snap.Listeners {
		k := Key(l)
		if seen[k] || !Exposed(l) || allow[k] || in.Counts[k] < ConfirmSamples {
			continue
		}
		seen[k] = true
		level := "warn"
		if sensitive[l.Port] {
			level = "bad"
		}
		name := l.Proc
		code, args := "exposure.open", map[string]any{"name": name, "port": l.Port}
		if l.Hidden {
			code, args = "exposure.open.hidden", map[string]any{"port": l.Port, "svc": ""}
			if l.Service != "" {
				args["svc"] = " (" + l.Service + ")"
			}
			name = "Layanan tidak dikenal"
			if l.Service != "" {
				name += " (" + l.Service + ")"
			}
		}
		out = append(out, Finding{
			ID:     "exposure-" + strings.NewReplacer(":", "-", "?", "x").Replace(k),
			Level:  level,
			Title:  fmt.Sprintf("%s terbuka ke jaringan rumah (port %d)", name, l.Port),
			Detail: "Menerima sambungan di alamat jaringan rumah, dan tidak ada aturan yang memblokirnya. Layanan lokal sebaiknya hanya di 127.0.0.1 atau Tailscale. Bila memang disengaja, tandai wajar di Sistem, Firewall & port.",

			Code: code,
			Args: args,
		})
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out
}

type Item struct {
	Listener
	Key    string `json:"key"`
	Status string `json:"status"`
}

func view(a *core.App, ss *store.Session) map[string]any {
	in := InputsNow(a)
	allow := allowSet(in.Allow)
	items := []Item{}
	if in.Snap != nil {
		for _, l := range in.Snap.Listeners {
			items = append(items, Item{Listener: l, Key: Key(l), Status: Status(l, allow)})
		}
	}
	fs := Findings(in)
	return map[string]any{
		"now": in.Snap, "stale": in.Stale, "items": items, "allowed": in.Allow, "defaults": DefaultAllow,
		"findings": len(fs), "confirm_samples": ConfirmSamples, "interval": int(SampleEvery.Seconds()),
		"can_edit": ss.Role == "admin" && ss.Via != "token",
	}
}

// Handler: GET /api/exposure
func Handler(a *core.App, w http.ResponseWriter, _ *http.Request, ss *store.Session) {
	core.WriteJSON(w, 200, view(a, ss))
}

func save(a *core.App, w http.ResponseWriter, list []string) bool {
	b, _ := json.Marshal(list)
	if a.Store.SetSetting(allowKey, string(b)) != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return false
	}
	return true
}

// Change: POST /api/exposure/allow and /api/exposure/revoke. Admin only; changing the allow list affects only the alerts.
func Change(add bool) func(*core.App, http.ResponseWriter, *http.Request, *store.Session) {
	return func(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
		if !core.AdminOnly(w, ss) {
			return
		}
		var in struct {
			Entry string `json:"entry"`
		}
		if !core.DecodeJSON(w, r, &in) {
			return
		}
		e := strings.ToLower(strings.TrimSpace(in.Entry))
		if !ValidEntry(e) {
			core.WriteError(w, 400, "entri harus berbentuk proses:port (mis. mailpit:8025), port 1-65535")
			return
		}
		cur := Allowed(a)
		has := false
		for _, x := range cur {
			if x == e {
				has = true
			}
		}
		act := "exposure_revoke"
		switch {
		case add && has, !add && !has:
			// idempotent: nothing changes
		case add:
			if len(cur) >= MaxAllow {
				core.WriteError(w, 400, fmt.Sprintf("daftar izin penuh (maks %d)", MaxAllow))
				return
			}
			act = "exposure_allow"
			if !save(a, w, append(cur, e)) {
				return
			}
			a.Store.Audit(ss.User, act, e, a.ClientIP(r), a.Now())
		default:
			next := []string{}
			for _, x := range cur {
				if x != e {
					next = append(next, x)
				}
			}
			if !save(a, w, next) {
				return
			}
			a.Store.Audit(ss.User, act, e, a.ClientIP(r), a.Now())
		}
		core.WriteJSON(w, 200, view(a, ss))
	}
}
