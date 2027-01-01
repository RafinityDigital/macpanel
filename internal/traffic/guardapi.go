package traffic

import (
	"cmp"
	"net/http"
	"net/netip"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

const maxEvents = 200

// whole: a list is [] in JSON, never null.
func whole[T any](v []T) []T { return append([]T{}, v...) }

// WAFAuto: POST /api/waf/auto {on, limit, home}. Turning it off also opens everything that was blocked by itself; home: false deletes the address of the home.
func WAFAuto(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		On    *bool `json:"on"`
		Limit *int  `json:"limit"`
		Home  *bool `json:"home"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	args, detail := []string{"waf", "auto", "set"}, []string{}
	if in.On != nil {
		v := map[bool]string{true: "on", false: "off"}[*in.On]
		args, detail = append(args, "--"+v), append(detail, v)
	}
	if in.Limit != nil {
		if !slices.Contains(core.GuardLimits, *in.Limit) {
			core.WriteError(w, 400, "batas blokir otomatis: 10, 20, atau 50 tanda serangan")
			return
		}
		args, detail = append(args, "--limit", strconv.Itoa(*in.Limit)), append(detail, "limit "+strconv.Itoa(*in.Limit))
	}
	if in.Home != nil {
		v := map[bool]string{true: "on", false: "off"}[*in.Home]
		args, detail = append(args, "--home", v), append(detail, "home_"+v)
	}
	if len(detail) == 0 {
		core.WriteError(w, 400, "tidak ada yang diubah")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "waf_auto", strings.Join(detail, " "), guarded(a, ss.User, "", args))
}

// WAFAutoLook: POST /api/waf/auto/look. The owner wants to see which address this home has on the internet now, so Cloudflare is asked. Otherwise that only happens
// right before somebody is blocked. No setting changes, so there is no step-up; a home that was blocked before is let in, and the history says why.
func WAFAutoLook(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "waf_auto", "look", guarded(a, "", "", []string{"waf", "auto", "look"}))
}

// WAFRelease: POST /api/waf/auto/release {ip, then}. Then: only open it (""), never block it again (allow), or keep it blocked (block). The last two are entries
// in the owner's own list; the CLI takes the automatic block away with them.
func WAFRelease(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ IP, Then string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	ip := core.BanKey(in.IP)
	if ip == "" {
		core.WriteError(w, 400, "alamat IP tidak valid (contoh: 203.0.113.7 atau 203.0.113.0/24)")
		return
	}
	args := []string{"waf", "ip", in.Then, ip}
	switch in.Then {
	case "":
		args = []string{"waf", "auto", "release", ip}
	case "allow":
	case "block":
		if me, err := netip.ParseAddr(a.ClientIP(r)); err == nil && prefixOf(ip).Contains(me.Unmap()) {
			core.WriteError(w, 400, "itu alamat perangkat yang sedang Anda pakai, jadi tidak bisa diblokir")
			return
		}
	default:
		core.WriteError(w, 400, "then: kosong, allow, atau block")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "waf_auto_release", cmp.Or(in.Then, "open")+" "+ip, guarded(a, ss.User, in.Then, args))
}

func prefixOf(key string) netip.Prefix {
	if ip, err := netip.ParseAddr(key); err == nil {
		return netip.PrefixFrom(ip, ip.BitLen())
	}
	p, _ := netip.ParsePrefix(key)
	return p
}

type eventRow struct {
	ID    string            `json:"id"`
	T     int64             `json:"t"`
	Kind  string            `json:"kind"`
	IP    string            `json:"ip"`
	CC    string            `json:"cc"`
	Sites []string          `json:"sites"`
	N     int64             `json:"n"`
	Until int64             `json:"until"`
	Why   string            `json:"why"`
	User  string            `json:"user"` // "" = by itself, or in the terminal
	What  string            `json:"what"` // a browser name, page or country of the owner's list
	Signs []store.GuardSign `json:"signs"`
}

// WAFEvents: GET /api/waf/events. What opened or closed an address and changed the owner's lists comes from the audit log, the rest from a table of its own.
func WAFEvents(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	p, ok := days(w, r, a.Now())
	if !ok {
		return
	}
	now := a.Now().Unix()
	own, err := a.Store.GuardEvents(p.since, now, maxEvents+1)
	if err != nil {
		core.WriteError(w, 500, "gagal membaca statistik")
		return
	}
	done, err := a.Store.AuditDone(max(p.since, a.Store.GuardFrom()), maxEvents+1, "public_on", "public_fixed", "public_off", "waf_ip", "waf_rule", "waf_body", "waf_body_allow", "waf_body_revoke", "public_attack", "public_attack_free", "waf_lists")
	if err != nil {
		core.WriteError(w, 500, "gagal membaca statistik")
		return
	}
	out := []eventRow{}
	for _, e := range own {
		out = append(out, ownEvents(e, p.since, now)...)
	}
	for _, x := range done {
		out = append(out, auditEvent(x))
	}
	for i := range out {
		out[i].Sites, out[i].Signs = whole(out[i].Sites), whole(out[i].Signs)
	}
	slices.SortStableFunc(out, func(x, y eventRow) int { return cmp.Compare(y.T, x.T) })
	core.WriteJSON(w, 200, map[string]any{"days": p.n, "events": out[:min(len(out), maxEvents)], "more": len(out) > maxEvents})
}

// ownEvents: a block is two events once it is over.
func ownEvents(e store.GuardEvent, since, now int64) []eventRow {
	id := strconv.FormatInt(e.ID, 10)
	if e.Kind != store.GuardBlock && e.Kind != store.GuardAgain {
		return []eventRow{{ID: "m" + id, T: e.T, Kind: e.Kind, Sites: e.Sites, N: e.N, Why: e.Why, User: e.User}}
	}
	out := []eventRow{}
	switch end := (eventRow{ID: "e" + id, IP: e.IP, CC: e.CC, Sites: e.Sites}); {
	case e.Ended > 0 && e.EndedHow != "off":
		end.T, end.Kind, end.Why, end.User = e.Ended, "release", e.EndedHow, e.EndedBy
		out = append(out, end)
	case e.Ended == 0 && e.Until <= now:
		end.T, end.Kind = e.Until, "expire"
		out = append(out, end)
	}
	if e.T >= since {
		out = append(out, eventRow{ID: "b" + id, T: e.T, Kind: e.Kind, IP: e.IP, CC: e.CC, Sites: e.Sites, N: e.N, Until: e.Until, Why: e.Why, Signs: e.Signs})
	}
	return out
}

// auditEvent reads the detail that the handlers write (sites/public.go, sites/publicdomain.go, api.go, attack.go and lists.go).
func auditEvent(x store.AuditRow) eventRow {
	first, rest, _ := strings.Cut(x.Detail, " ")
	e := eventRow{ID: "a" + strconv.FormatInt(x.ID, 10), T: x.At, User: x.User}
	switch x.Action {
	case "public_on":
		e.Kind, e.Why, e.Sites = "open", "temp", []string{first}
		ttl, _, _ := strings.Cut(rest, " ") // what follows is about its isolation
		if n, err := strconv.ParseInt(strings.TrimSuffix(strings.TrimPrefix(ttl, "ttl="), "m"), 10, 64); err == nil && n > 0 {
			e.Until = x.At + n*60
		}
	case "public_fixed":
		e.Kind, e.Why, e.Sites = "open", "fixed", []string{first}
	case "public_off":
		e.Kind, e.Sites = "close", []string{first}
	case "waf_ip":
		e.Kind, e.Why, e.IP = "list", first, rest
	case "waf_rule":
		e.Kind, e.Why, e.What = "list", first, rest
	case "waf_body":
		e.Kind, e.Why, e.Sites = "body", first, []string{rest}
	case "waf_body_allow", "waf_body_revoke":
		e.Kind, e.Sites = strings.TrimPrefix(x.Action, "waf_"), []string{first}
		e.What, _, _ = strings.Cut(rest, " ") // the page; the rule and the field are in Activity
	case "public_attack":
		e.Kind, e.Why, e.Sites = "attack", first, []string{rest}
	case "public_attack_free":
		e.Kind, e.Sites = "attack_free", []string{first}
	case "waf_lists":
		e.Kind, e.Why, e.What = "lists", first, rest // on, off or sources, and which ones
	}
	return e
}

type openRow struct {
	Site    string `json:"site"`
	URL     string `json:"url"`
	Kind    string `json:"kind"`
	Forever bool   `json:"forever"`
}

type emergency struct {
	Level string    `json:"level"`
	At    int64     `json:"at"`
	Open  []openRow `json:"open"`
	Lost  []string  `json:"lost"`
	Hook  bool      `json:"hook"` // the address for GitHub is open, or comes back with the others
}

var webURLRE = regexp.MustCompile(`^https://[a-z0-9.-]{1,253}$`)

// EmergencyGet: GET /api/public/emergency. What is open to the internet, and what the emergency mode does with it.
func EmergencyGet(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	var l core.Lenient[emergency]
	if _, ok := a.LabData([]string{"public", "emergency", "status", "--json"}, 30*time.Second, &l); !ok {
		core.WriteError(w, 502, "gagal membaca mode darurat")
		return
	}
	d := l.V
	u := core.Urgent{Level: d.Level, At: d.At}.Clean()
	d.Level, d.At = u.Level, u.At
	d.Open = slices.DeleteFunc(whole(d.Open), func(x openRow) bool { return !core.SiteRE.MatchString(x.Site) })
	d.Lost = slices.DeleteFunc(whole(d.Lost), func(n string) bool { return !core.SiteRE.MatchString(n) })
	for i := range d.Open {
		x := &d.Open[i]
		if x.Kind != "fixed" {
			x.Kind = "temp"
		}
		if !webURLRE.MatchString(x.URL) {
			x.URL = ""
		}
	}
	core.WriteJSON(w, 200, d)
}

// EmergencySet: POST /api/public/emergency {level}. Closing does not wait behind a long job; opening again does.
func EmergencySet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Level string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Level != "maint" && in.Level != "cut" && in.Level != "off" {
		core.WriteError(w, 400, "mode darurat: maint, cut, atau off")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args, ip := []string{"public", "emergency", in.Level}, a.ClientIP(r)
	after := func() {
		x := guardOf(a)
		x.file.Lock()
		defer x.file.Unlock()
		if g, err := core.ReadGuard(a); err == nil {
			x.follow(a, g, "", "", a.Now())
		}
	}
	if in.Level == "off" {
		core.RespondAsync(w, a.StartAsyncThen(ss, ip, "public_emergency", in.Level, args, "", after))
		return
	}
	core.RespondAsync(w, a.StartUrgent(ss, ip, "public_emergency", in.Level, args, "", after))
}

type testResult struct {
	ID     string `json:"id"`
	Result string `json:"result"`
}

var (
	testIDs     = regexp.MustCompile(`^[a-z_]{1,20}$`)
	testResults = []string{"stopped", "logged", "passed", "off", "error"}
)

// WAFTest: POST /api/sites/{name}/waf/test. The CLI sends harmless examples of attacks to the nginx of this Mac; they never reach the app.
func WAFTest(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, false)
	if !ok {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	var d struct {
		OK     bool         `json:"ok"`
		Mode   string       `json:"mode"`
		Auto   bool         `json:"auto"`
		Checks []testResult `json:"checks"`
	}
	why, ok := a.LabData([]string{"waf", "test", name, "--json"}, a.Timeout, &d)
	a.Store.Audit(ss.User, "waf_test", name+" -> "+map[bool]string{true: "ok", false: "gagal"}[ok], a.ClientIP(r), a.Now())
	if !ok {
		msg := core.LabWhy(why)
		if msg == "" {
			msg = "penjagaan situs ini tidak bisa diuji"
		}
		core.WriteError(w, 422, msg)
		return
	}
	if d.Mode != "block" && d.Mode != "off" {
		d.Mode = "log"
	}
	d.Checks = slices.DeleteFunc(whole(d.Checks), func(c testResult) bool { return !testIDs.MatchString(c.ID) || !slices.Contains(testResults, c.Result) })
	core.WriteJSON(w, 200, d)
}
