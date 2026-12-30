package traffic

import (
	"container/list"
	"hash/maphash"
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
)

type sign struct {
	store.GuardSign
	page uint64
}

type suspect struct {
	key, cc string
	signs   []sign // the oldest first
	due     bool   // over the limit: what was counted stays as it was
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
	lost  int64            // when an address was last pushed out by others while it was still counted
}

func newCounter() *counter {
	return &counter{limit: 20, seed: maphash.MakeSeed(), by: map[string]*list.Element{}, order: list.New(), hush: map[string]int64{}}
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
	ip, err := netip.ParseAddr(l.IP)
	if err != nil || !core.Outside(ip) {
		return
	}
	at = min(at, now)
	key, asked := core.VisitorKey(ip), l.U
	if what == core.SignMissing { // a page that asks for something missing every few seconds, each time as /x?_=<another number>, is one mistake of the site
		asked, _, _ = strings.Cut(asked, "?")
	}
	page := maphash.String(c.seed, site+" "+asked)
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.hush[key] > now {
		return
	}
	el := c.by[key]
	if el == nil {
		el = c.order.PushBack(&suspect{key: key})
		c.by[key] = el
	}
	s := el.Value.(*suspect)
	if !s.due {
		c.trim(s, at-signWindow)
	}
	if ccRE.MatchString(l.C) {
		s.cc = l.C
	}
	if len(s.signs) >= c.limit && !s.due { // no room in the list before; there may be now
		c.promote(s)
		return
	}
	// The same page again is no new sign. Otherwise an app that keeps asking for one address that looks like an attack gets its own visitors blocked.
	if len(s.signs) >= maxSignsEach || what != core.SignLogin && slices.ContainsFunc(s.signs, func(x sign) bool { return x.page == page }) {
		return
	}
	x := sign{store.GuardSign{T: at, Site: site, What: what, Status: l.S}, page}
	if (!s.due || len(s.signs) < maxShown) && c.bytes < maxPages {
		x.Path = strings.Clone(l.U[:min(len(l.U), maxSignURL)]) // a copy: the rest of a long address must not stay in memory
	}
	s.signs = append(s.signs, x)
	c.total++
	c.bytes += len(x.Path)
	c.order.MoveToBack(el)
	if len(s.signs) >= c.limit && !s.due {
		c.promote(s)
	}
	for c.total > maxSigns || len(c.by) > maxSuspects {
		c.remove(c.order.Front())
		c.lost = now
	}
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

// tidy sets the limit and lets go of whoever has been quiet.
func (c *counter) tidy(limit int, now int64) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.limit = limit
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
	at := func(x sign) bool { return x.Site == site }
	c.total, c.bytes = 0, 0
	for el := c.order.Front(); el != nil; {
		s, next := el.Value.(*suspect), el.Next()
		if s.signs = slices.DeleteFunc(s.signs, at); len(s.signs) == 0 {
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
		s.signs = slices.DeleteFunc(s.signs, at) // one that is no longer in order
		s.due = len(s.signs) >= c.limit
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
			x.Path = clip(core.CleanLog(x.Path), maxSignPath)
			signs = append(signs, x.GuardSign)
		}
	}
	slices.Sort(sites)
	return why, sites, signs
}
