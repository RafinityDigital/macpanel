package traffic

import (
	"cmp"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"hash/maphash"
	"log"
	"maps"
	"os"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// What visitors send in forms is checked by a program of its own (`panel inspect`), at the public addresses only. `macpanel waf body` runs it, keeps the
// settings, and reads what it wrote down. The panel shows that, gives it to the counter of attacks (counter.go), and watches whether the program answers, also
// while only a site under attack needs it (attack.go).

const (
	bodyLook  = 15 * time.Second
	bodyIdle  = 5 * time.Minute  // while no site uses it
	bodyFails = 2                // looks in a row before it is started again
	bodyRetry = 5 * time.Minute  // between two tries to start it again
	bodyHeal  = 15 * time.Second // shorter than core.QuickWait: the owner may be waiting for the same lock
	bodyGap   = time.Minute      // a longer time between two looks was not watched, so it does not count as logged
	bodySave  = 10 * time.Minute

	bodyRows    = 5000  // for a page: a script that repeats one request must not hide the rest
	bodyCount   = 20000 // the most that `waf body found` gives, for the counter: more than the program can look at in the time between two looks
	bodyGroups  = 100
	bodyRefused = 5 // the score from which a request is refused

	keyBodyAge  = "body_age"     // JSON: site -> bodyAge
	keyBodySeen = "body_counted" // the time of the last row that the counter had
)

var (
	bodyModes = []string{"off", "log", "block"}
	bodyWhys  = []string{"unused", "stopped", "stuck", "missing", "config"}
	bodyKinds = []string{"sqli", "xss", "rce", "lfi", "rfi", "php", "java", "scanner", "session", "upload", "protocol", "other"}

	bodyRulesRE = regexp.MustCompile(`^[0-9A-Za-z.-]{1,20}$`)
	bodyFieldRE = regexp.MustCompile(`^[A-Za-z0-9_.\[\]][A-Za-z0-9_.\-\[\]]{0,59}$`)
	bodyPageRE  = regexp.MustCompile(`^/[A-Za-z0-9._~!$&'()*+,;=:@%/\[\]-]{0,199}$`)
	maskedRE    = regexp.MustCompile(`/[^/]*(?:\*\*\*|\[disamarkan\])[^/]*`) // a part of the address that was a key
)

// bodyAllow: what is not checked any more. Rule 0 = nothing on that page is; Field "" = every field; a Page that ends with * = everything that begins like it;
// a * in a Field = every number (everyRow).
type bodyAllow struct {
	Rule  int    `json:"rule"`
	Page  string `json:"page"`
	Field string `json:"field"`
}

func (x bodyAllow) covers(rule int, page, field string) bool {
	if x.Rule != 0 && x.Rule != rule || x.Field != "" && x.Field != field && x.Field != everyRow(field) {
		return false
	}
	if begin, ok := strings.CutSuffix(x.Page, "*"); ok {
		return strings.HasPrefix(page, begin)
	}
	return x.Page == page
}

var starRE = regexp.MustCompile(`(^|[.\[])\*($|[.\]])`)

func bodyFieldOK(field string) bool {
	for range 2 {
		field = starRE.ReplaceAllString(field, "${1}0${2}")
	}
	return bodyFieldRE.MatchString(field)
}

func bodyPageOK(page string) bool {
	i := strings.IndexByte(page, '*')
	return bodyPageRE.MatchString(page) && (i < 0 || i == len(page)-1)
}

type bodySite struct {
	Site    string      `json:"site"`
	Mode    string      `json:"mode"`
	Chosen  bool        `json:"chosen"` // false = switched on by itself
	Public  bool        `json:"public"`
	Profile string      `json:"profile"`
	Allow   []bodyAllow `json:"allow"`
}

type bodySkips struct {
	Big     int64 `json:"big"`
	Fields  int64 `json:"fields"`
	Busy    int64 `json:"busy"`
	Encoded int64 `json:"encoded"`
}

type bodyStatus struct {
	Running bool       `json:"running"`
	Why     string     `json:"why"`
	Since   int64      `json:"since"`
	Limit   int64      `json:"limit"`
	Rules   string     `json:"rules"`
	Attack  bool       `json:"attack"` // it also signs the passes of a site under attack (attack.go)
	Sites   []bodySite `json:"sites"`
	Counts  struct {
		Checked int64     `json:"checked"`
		Blocked int64     `json:"blocked"`
		Would   int64     `json:"would"`
		Skipped bodySkips `json:"skipped"`
		Dropped int64     `json:"dropped"`
	} `json:"counts"`
}

// forms: some site has its forms checked.
func (s *bodyStatus) forms() bool {
	return slices.ContainsFunc(s.Sites, func(x bodySite) bool { return x.Public && x.Mode != "off" })
}

func (s *bodyStatus) site(name string) bodySite {
	if i := slices.IndexFunc(s.Sites, func(x bodySite) bool { return x.Site == name }); i >= 0 {
		return s.Sites[i]
	}
	return bodySite{Site: name, Mode: "log", Allow: []bodyAllow{}}
}

// readBody asks the CLI. false: nothing is known.
func readBody(a *core.App) (bodyStatus, bool) {
	var l core.Lenient[bodyStatus]
	if _, ok := a.LabData([]string{"waf", "body", "status", "--json"}, 30*time.Second, &l); !ok {
		return bodyStatus{}, false
	}
	s := l.V
	switch {
	case s.Running:
		s.Why = ""
	case !slices.Contains(bodyWhys, s.Why):
		s.Why = "stopped"
	}
	if !bodyRulesRE.MatchString(s.Rules) {
		s.Rules = ""
	}
	s.Limit = max(s.Limit, 0)
	s.Sites = slices.DeleteFunc(whole(s.Sites), func(x bodySite) bool { return !core.SiteRE.MatchString(x.Site) })
	for i := range s.Sites {
		x := &s.Sites[i]
		if !slices.Contains(bodyModes, x.Mode) {
			x.Mode = "off" // whatever it is, nobody may take it for being checked
		}
		if x.Profile != "wordpress" {
			x.Profile = "common"
		}
		x.Allow = slices.DeleteFunc(whole(x.Allow), func(y bodyAllow) bool {
			return y.Rule < 0 || !bodyPageOK(y.Page) || y.Field != "" && !bodyFieldOK(y.Field)
		})
	}
	return s, true
}

// bodyRow is one request in the record of the program. What was sent is never in it.
type bodyRow struct {
	T    int64      `json:"t"`
	Site string     `json:"h"`
	ID   string     `json:"i"` // the number of the request, the same as in the log of nginx
	IP   string     `json:"ip"`
	U    string     `json:"u"`
	V    string     `json:"v"` // log = below the limit, would = refused if the site blocked, block = refused, skip = not checked
	N    int        `json:"n"` // the score of the request
	Why  string     `json:"why"`
	R    []bodyRule `json:"r"`
}

type bodyRule struct {
	ID int      `json:"id"`
	K  string   `json:"k"`
	F  []string `json:"f"`
	S  int      `json:"s"`
	L  bool     `json:"l"` // in a long text
}

func kindOf(k string) string {
	if slices.Contains(bodyKinds, k) {
		return k
	}
	return "other"
}

// left: the rules that each field met, without what the owner allows. refused: also without that the request is one that a site in Block refuses.
func (x *bodyRow) left(allow []bodyAllow) (fields map[string][]bodyRule, refused bool) {
	fields, score := map[string][]bodyRule{}, x.N
	for _, r := range x.R {
		names := r.F
		if len(names) == 0 {
			names = []string{""}
		}
		open := false
		for _, f := range names {
			if f != "" && !bodyFieldRE.MatchString(f) {
				f = "?"
			}
			if !slices.ContainsFunc(allow, func(y bodyAllow) bool { return y.covers(r.ID, x.U, f) }) {
				fields[f], open = append(fields[f], r), true
			}
		}
		if !open {
			score -= max(r.S, 0)
		}
	}
	return fields, (x.V == "would" || x.V == "block") && (score == x.N || score >= bodyRefused)
}

// readFound: the latest rows, of one site or ("") of all, at most limit. The bool more: there were older ones.
func readFound(a *core.App, site string, since int64, limit int) (rows []bodyRow, more, ok bool) {
	var l core.Lenient[struct {
		Rows []core.Lenient[bodyRow] `json:"rows"`
		More bool                    `json:"more"`
	}]
	args := []string{"waf", "body", "found", "--json", "--limit", strconv.Itoa(limit)}
	if since > 0 {
		args = append(args, "--since", strconv.FormatInt(since, 10))
	}
	if site != "" {
		args = append(args, site)
	}
	if _, ok := a.LabData(args, 30*time.Second, &l); !ok {
		return nil, false, false
	}
	for _, x := range l.V.Rows {
		if core.SiteRE.MatchString(x.V.Site) && (site == "" || x.V.Site == site) && strings.HasPrefix(x.V.U, "/") {
			rows = append(rows, x.V)
		}
	}
	return rows, l.V.More || len(l.V.Rows) >= limit, true
}

// bodyGroup: everything of one kind that was found in one field of one page.
type bodyGroup struct {
	Page   string `json:"page"`
	Allow  string `json:"allow"` // the page as it can be allowed; "" = it cannot
	Field  string `json:"field"` // "" = the request as a whole, ? = a field whose name was not kept
	Kind   string `json:"kind"`
	Rules  []int  `json:"rules"`
	N      int64  `json:"n"`
	Last   int64  `json:"last"`
	Result string `json:"result"` // low = goes through in any mode, would = refused once the site blocks, block = refused
	Usual  bool   `json:"usual"`  // ordinary visitors send it as well (uses.go), so it does not count against anybody
}

var bodyRank = map[string]int{"low": 0, "would": 1, "block": 2}

// bodyPage: the address without what differs per visit, so that one form is one row, and without what looks like a key.
func bodyPage(u string) string {
	u, _, _ = strings.Cut(core.CleanLog(u), "?")
	u = maskedRE.ReplaceAllString(u, "/*")
	for range 2 { // neighbors share a slash
		u = idRE.ReplaceAllString(u, "/*$1")
	}
	if c := clip(u, 199); c != u {
		return c + "*"
	}
	return u
}

// allowPage: the entry that covers a page of bodyPage. A * can only stand at the end, so everything below that point is covered with it.
func allowPage(page string) string {
	if i := strings.IndexByte(page, '*'); i >= 0 {
		page = page[:i+1]
	}
	if !bodyPageOK(page) {
		return ""
	}
	return page
}

// groupBody adds up what was found. What the owner allowed since then is left out, and a request that is no longer refused without it counts as such.
func groupBody(rows []bodyRow, allow []bodyAllow) (out []bodyGroup, skipped bodySkips, more bool) {
	type key struct{ page, field, kind string }
	groups := map[key]*bodyGroup{}
	for _, x := range rows {
		if x.V == "skip" {
			switch x.Why {
			case "big":
				skipped.Big++
			case "fields":
				skipped.Fields++
			case "busy":
				skipped.Busy++
			case "encoded":
				skipped.Encoded++
			}
			continue
		}
		result, page, in := "low", bodyPage(x.U), map[key][]int{}
		fields, refused := x.left(allow)
		if refused {
			result = x.V
		}
		for f, rules := range fields {
			for _, r := range rules {
				k := key{page, everyRow(f), kindOf(r.K)}
				in[k] = append(in[k], r.ID)
			}
		}
		for k, ids := range in { // once per request, whatever number of rules it met
			g := groups[k]
			if g == nil {
				g = &bodyGroup{Page: k.page, Allow: allowPage(k.page), Field: k.field, Kind: k.kind, Rules: []int{}, Result: "low"}
				groups[k] = g
			}
			g.N, g.Last = g.N+1, max(g.Last, x.T)
			for _, id := range ids {
				if !slices.Contains(g.Rules, id) {
					g.Rules = append(g.Rules, id)
				}
			}
			if bodyRank[result] > bodyRank[g.Result] {
				g.Result = result
			}
		}
	}
	out = []bodyGroup{}
	for _, g := range groups {
		slices.Sort(g.Rules)
		out = append(out, *g)
	}
	slices.SortFunc(out, func(x, y bodyGroup) int {
		return cmp.Or(cmp.Compare(bodyRank[y.Result], bodyRank[x.Result]), cmp.Compare(y.Last, x.Last), cmp.Compare(x.Page, y.Page), cmp.Compare(x.Field, y.Field), cmp.Compare(x.Kind, y.Kind))
	})
	return out[:min(len(out), bodyGroups)], skipped, len(out) > bodyGroups
}

// ---------- in the background ----------

// bodyAge: for how long the forms of a site were really checked in this mode. The time that the Mac slept or the program was down does not count, because
// "nothing was found for a week" is what the owner goes by before a site starts to refuse.
type bodyAge struct {
	Mode string `json:"mode"`
	Secs int64  `json:"secs"`
}

type bodyWatch struct {
	run  sync.Mutex // one look at a time
	next time.Time
	heal time.Time // not before this again
	gen  uint64    // core.App.MutGen at the last look: after an action a site may have been opened
	last time.Time // the last look at which the program answered
	save time.Time

	// What the counter of attacks had.
	since, found int64            // of the program: when it started, and how many requests it would refuse or refused
	again        bool             // look once more: the last rows may have been on their way to the file
	from         int64            // older rows were counted before the panel started
	had          map[uint64]int64 // rows of the last minutes
	seed         maphash.Seed     // of had
	allow        map[string][]bodyAllow

	mu      sync.Mutex // the fields below
	looked  bool       // since the panel started
	needed  bool       // some site used it the last time this was known
	forms   bool       // and its forms were checked
	attack  bool       // or it was under attack
	running bool
	blocked int // public sites that refuse, as far as known
	fails   int
	down    bool // starting it again did not help
	ages    map[string]bodyAge
}

func bodyOf(a *core.App) *bodyWatch { return core.Local[bodyWatch](a, "body") }

// BodyDown: forms are not checked although a site wants it, and starting the program again did not help. blocked: how many sites count on it to refuse.
// known: false until the panel is sure: right after it started, and after the first look that failed.
func BodyDown(a *core.App) (down bool, blocked int, known bool) {
	x := bodyOf(a)
	x.mu.Lock()
	defer x.mu.Unlock()
	return x.down && x.forms, x.blocked, x.looked && (x.down || x.fails == 0)
}

// load reads the ages once. Call it with mu held.
func (x *bodyWatch) load(a *core.App) {
	if x.ages == nil {
		x.ages = map[string]bodyAge{}
		_ = json.Unmarshal([]byte(a.Store.Setting(keyBodyAge, "{}")), &x.ages)
	}
}

// logged: seconds that this site was checked in the mode that it has now.
func (x *bodyWatch) logged(a *core.App, s bodySite) int64 {
	x.mu.Lock()
	defer x.mu.Unlock()
	x.load(a)
	if g := x.ages[s.Site]; g.Mode == s.Mode {
		return g.Secs
	}
	return 0
}

// age adds the time since the last look. A site that was closed keeps what it had.
func (x *bodyWatch) age(a *core.App, s *bodyStatus, now time.Time) {
	add := now.Sub(x.last)
	if add < 0 || add > bodyGap {
		add = 0
	}
	x.last = now
	x.mu.Lock()
	defer x.mu.Unlock()
	x.load(a)
	next, changed := map[string]bodyAge{}, len(s.Sites) < len(x.ages)
	for _, y := range s.Sites {
		g, had := x.ages[y.Site]
		switch {
		case y.Mode == "off", !y.Public && (!had || g.Mode != y.Mode):
			changed = changed || had
			continue
		case g.Mode != y.Mode:
			g, changed = bodyAge{Mode: y.Mode}, true
		case y.Public:
			g.Secs += int64(add / time.Second)
		}
		next[y.Site] = g
	}
	x.ages = next
	if !changed && now.Sub(x.save) < bodySave {
		return
	}
	if b, err := json.Marshal(next); err == nil && a.Store.SetSetting(keyBodyAge, string(b)) == nil {
		x.save = now
	}
}

// count gives the counter of attacks what was found since the last look.
func (x *bodyWatch) count(a *core.App, s *bodyStatus, now time.Time) {
	g, err := core.ReadGuard(a)
	if errors.Is(err, os.ErrNotExist) || err == nil && !g.On {
		x.from, x.had = now.Unix(), nil // what happens while it is off is not counted later
		return
	}
	c, allow := guardOf(a).count, map[string][]bodyAllow{}
	for _, y := range s.Sites {
		if allow[y.Site] = y.Allow; x.allow != nil && !slices.Equal(x.allow[y.Site], y.Allow) {
			c.excuse(y.Site, y.Allow)
		}
	}
	x.allow = allow
	if x.had == nil {
		last, _ := strconv.ParseInt(a.Store.Setting(keyBodySeen, "0"), 10, 64)
		x.had, x.seed, x.from, x.again = map[uint64]int64{}, maphash.MakeSeed(), max(x.from, last), true
	}
	if n := s.Counts.Would + s.Counts.Blocked; n != x.found || s.Since != x.since {
		x.found, x.since, x.again = n, s.Since, true
	} else if !x.again {
		return
	} else {
		x.again = false
	}
	rows, _, ok := readFound(a, "", now.Unix()-signLate, bodyCount)
	if !ok {
		x.again = true
		return
	}
	last, gone := int64(0), a.Store.TrafficGone()
	banned := func(ip string) bool { return a.Store.GuardRepeated(ip, now.Unix()-againDays*24*3600) }
	for _, r := range slices.Backward(rows) { // the oldest first
		id := maphash.String(x.seed, fmt.Sprint(r.T, r.ID, r.IP, r.U, r.R))
		if _, had := x.had[id]; had || r.T <= max(x.from, gone[r.Site], now.Unix()-signLate) || r.T > now.Unix()+3600 {
			continue
		}
		x.had[id], last = r.T, max(last, min(r.T, now.Unix()))
		c.form(&r, allow[r.Site], now.Unix(), banned)
	}
	maps.DeleteFunc(x.had, func(_ uint64, at int64) bool { return at <= now.Unix()-signLate })
	if last > 0 {
		_ = a.Store.SetSetting(keyBodySeen, strconv.FormatInt(last, 10))
	}
}

// BodyTick looks whether the program answers, and has it started again when it does not.
func BodyTick(a *core.App, now time.Time) {
	x := bodyOf(a)
	x.run.Lock()
	defer x.run.Unlock()
	x.mu.Lock()
	idle := x.looked && !x.needed
	x.mu.Unlock()
	gen := a.MutGen.Load()
	if now.Before(x.next) && (!idle || gen == x.gen) {
		return
	}
	if !a.Mu.TryLock() { // an update or another action may be starting it again, so silence says nothing now. But an attacker does not wait for that.
		if s, ok := readBody(a); ok {
			x.count(a, &s, now)
		}
		x.next = now.Add(bodyLook)
		return
	}
	defer a.Mu.Unlock()
	x.gen = gen
	s, fails := x.look(a, now)
	if fails >= bodyFails && s.Why != "missing" && !now.Before(x.heal) { // a panel without the program cannot be healed by starting it
		x.heal = now.Add(bodyRetry)
		if res := a.RunLabTimeout([]string{"waf", "body", "_heal"}, "", bodyHeal); res.Code != 0 && !x.down { // said once
			log.Printf("pemeriksa isi formulir tidak bisa dimulai ulang: %v", refused(res))
		}
		_, fails = x.look(a, now)
	}
	x.mu.Lock()
	defer x.mu.Unlock()
	x.down = fails >= bodyFails
	x.next = now.Add(bodyLook)
	if !x.needed {
		x.next = now.Add(bodyIdle)
	}
}

// look asks once. fails: how often in a row it did not answer; an answer of the CLI that cannot be read only counts while a site is known to use it.
func (x *bodyWatch) look(a *core.App, now time.Time) (s bodyStatus, fails int) {
	s, ok := readBody(a)
	if ok && s.Running {
		x.age(a, &s, now)
	}
	if ok {
		x.count(a, &s, now)
	}
	x.mu.Lock()
	defer x.mu.Unlock()
	x.looked = true
	if ok {
		x.forms, x.attack, x.running, x.blocked = s.forms(), s.Attack, s.Running, 0
		x.needed = x.forms || x.attack
		for _, y := range s.Sites {
			if y.Public && y.Mode == "block" {
				x.blocked++
			}
		}
	}
	if ok && (s.Running || s.Why == "unused") || !x.needed {
		x.fails = 0
	} else {
		x.fails++
	}
	return s, x.fails
}

func runBody(ctx context.Context, a *core.App) {
	tk := time.NewTicker(bodyLook / 3)
	defer tk.Stop()
	for {
		BodyTick(a, a.Now())
		AttackTick(a, a.Now())
		select {
		case <-ctx.Done():
			return
		case <-tk.C:
		}
	}
}
