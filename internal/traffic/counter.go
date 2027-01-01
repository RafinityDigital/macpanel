package traffic

import (
	"container/list"
	"fmt"
	"hash/maphash"
	"maps"
	"net/http"
	"net/netip"
	"regexp"
	"slices"
	"strings"
	"sync"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// The counter of attacks. It sees every line that collect reads, and keeps in memory who showed how many signs of an attack at a public address in the last
// five minutes. Everything in it is limited: whoever sends a lot must not be able to make the panel slow or large.

const (
	signWindow = 5 * 60  // seconds
	signLate   = 10 * 60 // older lines, from before the panel was started, are not counted
	hushFor    = 10 * 60 // an address that the CLI does not want to block is not counted for this long

	// Enough signs for all addresses to get to the usual limit. With less room, many addresses that attack in turn would push each other out, and none of them
	// would ever be blocked.
	maxSuspects  = 20000
	maxSigns     = maxSuspects*20 + maxDue*maxSignsEach
	maxSignsEach = 100      // of one that is over the limit
	maxDue       = 1000     // the CLI blocks no more than this many
	maxPages     = 16 << 20 // bytes; above it only the addresses of the pages are missing in the history
	maxSignURL   = 300      // bytes of one page in memory: masking has to see more than what is shown
	maxSignPath  = 160      // bytes of one page in the history
	maxShown     = 20       // signs in the history
	maxFormRules = 100

	// Forms alone block an address after this many signs, so this many requests that each met a rule for the first time, in so short a time. An editor that saves an
	// article full of code by itself, a forum with code in every answer, and an import of such articles get to less than half of it; TestCountARecord measures that again.
	formBurst  = 10
	formWindow = 90 // seconds
)

type sign struct {
	T                int64
	Site, What, Path string
	Status           int32
	req              uint32 // the number of the request; 0 = it had none
	page             uint64
	form             *formSign
}

type suspect struct {
	key, cc string
	signs   []sign // the oldest first
	due     bool   // over the limit: what was counted stays as it was
	mixed   int64  // when findings in more than one field were last seen
}

type counter struct {
	mu    sync.Mutex
	limit int
	seed  maphash.Seed
	by    map[string]*list.Element
	order *list.List // of *suspect; in front the one that was quiet for the longest
	total int        // signs
	bytes int        // of their pages
	due   []*suspect
	hush  map[string]int64 // key -> until
	uses  *uses            // what ordinary visitors send in forms
	lost  int64            // when an address was last pushed out by others while it was still counted
}

func newCounter() *counter {
	return &counter{limit: 20, seed: maphash.MakeSeed(), by: map[string]*list.Element{}, order: list.New(), hush: map[string]int64{}, uses: newUses()}
}

var (
	// What a page asks for by itself: one that is missing says something about the site, not about the visitor.
	assetRE  = regexp.MustCompile(`(?i)\.(?:png|jpe?g|gif|webp|avif|svg|ico|bmp|heic|css|less|scss|m?js|cjs|jsx|tsx?|map|woff2?|ttf|otf|eot|mp[34]|m4[av]|mov|webm|og[agv]|wav|aac|flac|m3u8|vtt)$`)
	askedRE  = regexp.MustCompile(`(?i)^/(?:favicon\.ico|robots\.txt|ads\.txt|sitemap[^/]*\.xml|apple-touch-icon[^/]*|manifest[^/]*|browserconfig\.xml|\.well-known/.*)$`)
	engineRE = regexp.MustCompile(`(?i)googlebot|bingbot|applebot|duckduckbot|yandexbot|baiduspider`) // they follow old links
)

// signOf: what this request says about its sender, or "". It has to look before stopped(), which writes over the rule. What the owner refused by country,
// browser or address is no sign, and neither is the limit per visitor.
func signOf(l *line) string {
	switch {
	case l.V == "path":
		return core.SignPath
	case l.Q == 1 && (l.V == "" || l.V == "log"): // before the rule: a program that guesses passwords uses one address all the time
		return core.SignLogin
	case (l.V == "block" || l.V == "log") && core.AttackRule(l.R):
		return l.R
	case l.V == "" && l.S == 404 && !engineRE.MatchString(l.A):
		if u, _, _ := strings.Cut(l.U, "?"); !assetRE.MatchString(u) && !askedRE.MatchString(u) {
			return core.SignMissing
		}
	}
	return ""
}

// see counts one line of the log.
func (c *counter) see(l *line, site string, now int64) {
	at := int64(l.T)
	if !strings.HasSuffix(l.Host, core.PublicSuffix) || at < now-signLate {
		return
	}
	what := signOf(l)
	if what == "" {
		return
	}
	key, asked := stranger(l.IP), l.U
	if key == "" {
		return
	}
	if what == core.SignMissing { // a page that asks for something missing every few seconds, each time as /x?_=<another number>, is one mistake of the site
		asked, _, _ = strings.Cut(asked, "?")
	}
	x := sign{T: min(at, now), Site: site, What: what, Path: l.U, Status: int32(l.S), req: c.number(l.I), page: maphash.String(c.seed, site+" "+asked)}
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.hush[key] <= now {
		c.put(key, l.C, x, now)
	}
}

// stranger: under which key this address is counted, "" = it is not.
func stranger(addr string) string {
	ip, err := netip.ParseAddr(addr)
	if err != nil || !core.Outside(ip) {
		return ""
	}
	return core.VisitorKey(ip)
}

func (c *counter) number(id string) uint32 {
	if id == "" {
		return 0
	}
	return uint32(maphash.String(c.seed, id)) //nolint:gosec // a shorter hash is enough to tell the requests of one visitor apart
}

// put adds a sign to what is known about a visitor. Call it with mu held.
func (c *counter) put(key, cc string, x sign, now int64) {
	c.uses.doubt(key, x.form)
	el := c.by[key]
	if el == nil {
		el = c.order.PushBack(&suspect{key: key})
		c.by[key] = el
	}
	s := el.Value.(*suspect)
	if !s.due {
		c.trim(s, x.T-signWindow)
	}
	if ccRE.MatchString(cc) {
		s.cc = cc
	}
	if !s.due && c.full(s) { // no room in the list before; there may be now
		c.promote(s)
		return
	}
	// The same page again is no new sign. Otherwise an app that keeps asking for one address that looks like an attack gets its own visitors blocked. And one
	// request is one sign, also when both its address and its contents look like an attack.
	if len(s.signs) >= maxSignsEach || slices.ContainsFunc(s.signs, func(y sign) bool {
		return y.page == x.page && x.What != core.SignLogin || x.req != 0 && y.req == x.req && (y.form == nil) != (x.form == nil)
	}) {
		return
	}
	if x.form != nil || (!s.due || len(s.signs) < maxShown) && c.bytes < maxPages {
		x.Path = strings.Clone(x.Path[:min(len(x.Path), maxSignURL)]) // a copy: the rest of a long address must not stay in memory
	} else {
		x.Path = ""
	}
	i := len(s.signs)
	for i > 0 && s.signs[i-1].T > x.T { // what was found in forms is read a little later than the log
		i--
	}
	s.signs = slices.Insert(s.signs, i, x)
	c.total++
	c.bytes += len(x.Path)
	c.order.MoveToBack(el)
	if !s.due && c.full(s) {
		c.promote(s)
	}
	for c.total > maxSigns || len(c.by) > maxSuspects {
		c.remove(c.order.Front())
		c.lost = now
	}
}

// full: this address has to be blocked. Next to other signs, forms make up no more than half of the limit.
func (c *counter) full(s *suspect) bool {
	var at [formBurst]int64 // when the last ones were
	forms := 0
	for _, x := range s.signs {
		if x.form == nil {
			continue
		}
		at[forms%formBurst] = x.T
		if forms++; forms >= formBurst && x.T-at[forms%formBurst] < formWindow {
			return true
		}
	}
	return len(s.signs)-forms+min(forms, c.limit/2) >= c.limit
}

// formSign: what the rules found in one field of one form.
type formSign struct {
	spot
	name  string // of the field, as it was sent
	kind  string // the one that weighs most
	kinds []string
	rules []int // without those that do not count
	met   []int // in the whole request
}

// form counts a request whose contents look like an attack. allow: what the owner allows on that site. The difference between an attacker and somebody who writes
// an article is not one finding but the pattern: the first keeps trying something else, the second repeats himself, on however many pages and in however many
// fields. So only a request that meets a rule which this visitor did not meet in the last five minutes is a sign. What was found in a long text is none, because
// articles are long and the values that tools try are short, and neither is what ordinary visitors send there as well.
func (c *counter) form(x *bodyRow, allow []bodyAllow, now int64, banned func(string) bool) {
	at, key := min(x.T, now), stranger(x.IP)
	if x.V != "would" && x.V != "block" || at < now-signLate || key == "" {
		return
	}
	fields, refused := x.left(allow)
	if !refused {
		return
	}
	all := []*formSign{}
	for _, name := range slices.Sorted(maps.Keys(fields)) {
		all = append(all, signIn(x, name, fields[name]))
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.hush[key] > now {
		return
	}
	s := &suspect{}
	if el := c.by[key]; el != nil {
		if s = el.Value.(*suspect); !s.due {
			c.trim(s, at-signWindow)
		}
	}
	odd := func(f *formSign) bool { return !c.uses.usual(f.spot, f.kinds) }
	open := slices.DeleteFunc(slices.Clone(all), func(f *formSign) bool { return !odd(f) })
	mixed := len(open) > 1 || len(open) == 1 && slices.ContainsFunc(s.signs, func(y sign) bool { return y.form != nil && y.form.spot != open[0].spot })
	if mixed {
		s.mixed = at
		c.uses.doubt(key, nil)
	}
	for _, f := range all {
		if s.mixed > at-signWindow || len(open) == 1 && open[0] != f { // something else is wrong with this request, or was before
			continue
		}
		for _, k := range f.kinds {
			if !slices.ContainsFunc(s.signs, func(y sign) bool { return y.form == nil || y.form.spot != f.spot || !slices.Contains(y.form.kinds, k) }) {
				c.uses.add(use{f.spot, k}, key, at, banned)
			}
		}
	}
	open = slices.DeleteFunc(open, func(f *formSign) bool { return !odd(f) }) // this visitor may have been the one who was still missing
	known, met := map[int]bool{}, []int{}
	for _, z := range s.signs {
		if z.form != nil {
			for _, id := range z.form.met {
				known[id] = true
			}
		}
	}
	for _, f := range open {
		met = append(met, f.rules...)
	}
	slices.Sort(met)
	met = slices.Compact(met)
	for _, f := range open {
		if !slices.ContainsFunc(f.rules, func(id int) bool { return !known[id] }) {
			continue
		}
		f.met = met[:min(len(met), maxFormRules)]
		y := sign{T: at, Site: x.Site, What: core.SignForm, Path: x.U, req: c.number(x.ID), form: f, page: maphash.String(c.seed, fmt.Sprint("\x00", f.spot, f.rules))}
		if x.V == "block" {
			y.Status = http.StatusForbidden
		}
		c.put(key, "", y, now)
		if el := c.by[key]; mixed && el != nil { // it may be new
			el.Value.(*suspect).mixed = at
		}
		return
	}
}

func signIn(x *bodyRow, name string, rules []bodyRule) *formSign {
	f, most := &formSign{spot: spotOf(x.Site, x.U, name), name: name}, map[string]int{}
	for _, r := range rules {
		k := kindOf(r.K)
		if !slices.Contains(f.kinds, k) {
			f.kinds = append(f.kinds, k)
		}
		if r.S <= 0 || r.L {
			continue
		}
		if len(f.rules) < maxFormRules && !slices.Contains(f.rules, r.ID) {
			f.rules = append(f.rules, r.ID)
		}
		if most[k] += r.S; f.kind == "" || most[k] > most[f.kind] {
			f.kind = k
		}
	}
	slices.Sort(f.rules)
	return f
}

// excuse drops the signs that the owner allows since then.
func (c *counter) excuse(site string, allow []bodyAllow) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.purge(func(x sign) bool {
		return x.form != nil && x.Site == site && slices.ContainsFunc(x.form.rules, func(id int) bool {
			return slices.ContainsFunc(allow, func(y bodyAllow) bool { return y.covers(id, x.Path, x.form.name) })
		})
	})
}

func (c *counter) usual(site string, g *bodyGroup) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.uses.usual(spotOf(site, g.Page, g.Field), []string{g.Kind})
}

// promote puts an address in the list of those that have to be blocked, when there is room.
func (c *counter) promote(s *suspect) {
	if len(c.due) < maxDue {
		s.due = true
		c.due = append(c.due, s)
	}
}

// less takes signs out of the sums.
func (c *counter) less(signs []sign) {
	c.total -= len(signs)
	for _, x := range signs {
		c.bytes -= len(x.Path)
	}
}

// trim drops the signs up to that moment.
func (c *counter) trim(s *suspect, before int64) {
	n := 0
	for n < len(s.signs) && s.signs[n].T <= before {
		n++
	}
	c.less(s.signs[:n])
	s.signs = slices.Delete(s.signs, 0, n)
}

// remove forgets an address. One that is over the limit stays in that list.
func (c *counter) remove(el *list.Element) {
	s := el.Value.(*suspect)
	c.order.Remove(el)
	delete(c.by, s.key)
	c.less(s.signs)
}

// drop: these addresses start from zero.
func (c *counter) drop(keys ...string) {
	c.mu.Lock()
	defer c.mu.Unlock()
	for _, k := range keys {
		if el := c.by[k]; el != nil {
			c.remove(el)
		}
	}
	c.due = slices.DeleteFunc(c.due, func(s *suspect) bool { return slices.Contains(keys, s.key) })
}

// ignore drops an address and does not count it for a while: the CLI refused it, and would again.
func (c *counter) ignore(key string, now int64) {
	c.drop(key)
	c.mu.Lock()
	defer c.mu.Unlock()
	c.hush[key] = now + hushFor
}

// judge sets the limit. Lines of the log were counted by the one from before, so everybody is looked at again. Call it with mu held.
func (c *counter) judge(limit int, now int64) {
	if limit == c.limit {
		return
	}
	c.limit = limit
	c.due = slices.DeleteFunc(c.due, func(s *suspect) bool {
		s.due = c.full(s)
		return !s.due
	})
	for el := c.order.Front(); el != nil; el = el.Next() {
		if s := el.Value.(*suspect); !s.due {
			if c.trim(s, now-signWindow); c.full(s) {
				c.promote(s)
			}
		}
	}
}

// tidy sets the limit and lets go of whoever has been quiet.
func (c *counter) tidy(limit int, now int64) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.judge(limit, now)
	for el := c.order.Front(); el != nil; {
		s, next := el.Value.(*suspect), el.Next()
		if n := len(s.signs); n > 0 && s.signs[n-1].T > now-signWindow {
			break
		}
		if !s.due {
			c.remove(el)
		}
		el = next
	}
	for k, until := range c.hush {
		if until <= now {
			delete(c.hush, k)
		}
	}
}

// waiting: copies of the ones over the limit, in the order in which they got there.
func (c *counter) waiting() []suspect {
	c.mu.Lock()
	defer c.mu.Unlock()
	out := make([]suspect, 0, len(c.due))
	for _, s := range c.due {
		x := *s
		x.signs = slices.Clone(s.signs)
		out = append(out, x)
	}
	return out
}

// forget drops what was counted at one site; "" = at all of them.
func (c *counter) forget(site string) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if site == "" {
		c.by, c.total, c.bytes, c.due = map[string]*list.Element{}, 0, 0, nil
		c.order.Init()
		return
	}
	c.purge(func(x sign) bool { return x.Site == site })
}

// purge drops the signs that are picked. Call it with mu held.
func (c *counter) purge(pick func(sign) bool) {
	c.total, c.bytes = 0, 0
	for el := c.order.Front(); el != nil; {
		s, next := el.Value.(*suspect), el.Next()
		if s.signs = slices.DeleteFunc(s.signs, pick); len(s.signs) == 0 {
			c.order.Remove(el)
			delete(c.by, s.key)
		}
		c.total += len(s.signs)
		for _, x := range s.signs {
			c.bytes += len(x.Path)
		}
		el = next
	}
	c.due = slices.DeleteFunc(c.due, func(s *suspect) bool {
		s.signs = slices.DeleteFunc(s.signs, pick) // one that is no longer in order
		s.due = c.full(s)
		return !s.due
	})
}

// sum: what the history shows about a blocked address.
func (s *suspect) sum() (why string, sites []string, signs []store.GuardSign) {
	n := map[string]int{}
	for _, x := range s.signs {
		if n[x.What]++; n[x.What] > n[why] {
			why = x.What
		}
		if !slices.Contains(sites, x.Site) {
			sites = append(sites, x.Site)
		}
		if len(signs) < maxShown {
			g := store.GuardSign{T: x.T, Site: x.Site, What: x.What, Path: clip(core.CleanLog(x.Path), maxSignPath), Status: int(x.Status)}
			if x.form != nil {
				g.Field, g.Kind = x.form.name, x.form.kind
			}
			signs = append(signs, g)
		}
	}
	slices.Sort(sites)
	return why, sites, signs
}
