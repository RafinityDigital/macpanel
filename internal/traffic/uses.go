package traffic

import (
	"regexp"
	"slices"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// What ordinary visitors send in a form. An editor that sends HTML looks like an attack in every article, for everybody who writes one. Once enough different
// visitors, who did nothing else, sent the same kind of input to the same field on more than one day, it says nothing about who sends it, and it is no sign any
// more. That is all it does: it is still written down, and a site that blocks still refuses it until the owner allows it. So somebody with many addresses can
// open nothing this way.

const (
	useVisitors = 3
	useDays     = 2
	maxUsesEach = 200  // fields of one site
	maxUses     = 2000 // of all sites
	maxWitness  = 8    // visitors of one field
)

// indexRE: a part of the name of a field that is only a number, as in rows[17][text]. Every row of an import is the same field.
var indexRE = regexp.MustCompile(`(^|[.\[])[0-9]+($|[.\]])`)

// spot is one field of one form.
type spot struct{ site, page, field string }

func spotOf(site, url, field string) spot { return spot{site, bodyPage(url), everyRow(field)} }

func everyRow(field string) string {
	for range 2 { // neighbors share a dot
		field = indexRE.ReplaceAllString(field, "$1*$2")
	}
	return field
}

type use struct {
	spot
	kind string
}

type seen struct{ first, last int64 }

type uses struct {
	all   map[use]map[string]seen // by visitor
	of    map[string]int          // visitor -> in how many of them
	dirty map[use]bool
	loc   *time.Location
}

func newUses() *uses {
	return &uses{all: map[use]map[string]seen{}, of: map[string]int{}, dirty: map[use]bool{}, loc: time.Local}
}

func (u *uses) day(at int64) int64 { return dayOf(time.Unix(at, 0).In(u.loc)) }

func (u *uses) days(m map[string]seen) int {
	d := map[int64]bool{}
	for _, x := range m {
		d[u.day(x.first)], d[u.day(x.last)] = true, true
	}
	return len(d)
}

// usual: the kinds that were found in this field are what ordinary visitors send there.
func (u *uses) usual(p spot, kinds []string) bool {
	return !slices.ContainsFunc(kinds, func(k string) bool {
		m := u.all[use{p, k}]
		return len(m) < useVisitors || u.days(m) < useDays
	})
}

// add remembers a visitor who did nothing else. banned is only asked about a new one.
func (u *uses) add(x use, key string, at int64, banned func(string) bool) {
	m := u.all[x]
	if was, ok := m[key]; ok {
		if at > was.last && u.day(at) != u.day(was.last) { // once a day is enough
			m[key], u.dirty[x] = seen{was.first, at}, true
		}
		return
	}
	if banned(key) || m == nil && !u.room(x.site) {
		return
	}
	next := map[string]seen{key: {at, at}}
	oldest := ""
	for k, v := range m {
		next[k] = v
		if oldest == "" || v.last < m[oldest].last {
			oldest = k
		}
	}
	if len(next) > maxWitness { // a later visitor takes the place of the first one, as long as the days stay different
		delete(next, oldest)
		if n := u.days(next); n < useDays && n <= u.days(m) {
			return
		}
		u.less(oldest)
	}
	u.all[x], u.dirty[x] = next, true
	u.of[key]++
}

func (u *uses) less(key string) {
	if u.of[key]--; u.of[key] <= 0 {
		delete(u.of, key)
	}
}

// room makes a place for one more field. What is known already stays; of the others the one that was quiet for the longest goes.
func (u *uses) room(site string) bool {
	all, here := 0, 0
	var old, oldHere use
	age, ageHere := int64(0), int64(0)
	for x, m := range u.all {
		all++
		if x.site == site {
			here++
		}
		if u.usual(x.spot, []string{x.kind}) {
			continue
		}
		last := int64(0)
		for _, v := range m {
			last = max(last, v.last)
		}
		if old == (use{}) || last < age {
			old, age = x, last
		}
		if x.site == site && (oldHere == (use{}) || last < ageHere) {
			oldHere, ageHere = x, last
		}
	}
	if here >= maxUsesEach {
		return u.drop(oldHere)
	}
	return all < maxUses || u.drop(old)
}

func (u *uses) drop(x use) bool {
	m, ok := u.all[x]
	for key := range m {
		u.less(key)
	}
	delete(u.all, x)
	if ok {
		u.dirty[x] = true
	}
	return ok
}

// doubt: this visitor showed a sign of an attack. He says nothing about what is ordinary any more, except about that same field when f is one.
func (u *uses) doubt(key string, f *formSign) {
	if u.of[key] == 0 {
		return
	}
	u.cut(func(x use, who string, _ seen) bool {
		return who == key && (f == nil || x.spot != f.spot || !slices.Contains(f.kinds, x.kind))
	})
}

// cut takes out what is picked.
func (u *uses) cut(pick func(use, string, seen) bool) {
	for x, m := range u.all {
		for key, v := range m {
			if pick(x, key, v) {
				delete(m, key)
				u.less(key)
				u.dirty[x] = true
			}
		}
		if len(m) == 0 {
			delete(u.all, x)
		}
	}
}

// ---------- in the database ----------

func (c *counter) loadUses(a *core.App) {
	list, _ := a.Store.FormUses()
	c.mu.Lock()
	defer c.mu.Unlock()
	c.uses.loc = a.Now().Location()
	for _, x := range list {
		k := use{spot{x.Site, x.Page, x.Field}, x.Kind}
		if c.uses.all[k] == nil {
			c.uses.all[k] = map[string]seen{}
		}
		c.uses.all[k][x.IP] = seen{x.First, x.Last}
		c.uses.of[x.IP]++
	}
}

// saveUses writes down what changed, and forgets the sites that were removed: those are gone from the database already.
func (c *counter) saveUses(a *core.App) error {
	c.mu.Lock()
	if len(c.uses.all) > 0 {
		gone := a.Store.TrafficGone()
		c.uses.cut(func(x use, _ string, v seen) bool { return v.last <= gone[x.site] })
	}
	m := map[store.FormUse][]store.FormUse{}
	for x := range c.uses.dirty {
		k := store.FormUse{Site: x.site, Page: x.page, Field: x.field, Kind: x.kind}
		m[k] = nil
		for key, v := range c.uses.all[x] {
			m[k] = append(m[k], store.FormUse{IP: key, First: v.first, Last: v.last})
		}
	}
	clear(c.uses.dirty)
	c.mu.Unlock()
	if len(m) == 0 {
		return nil
	}
	return a.Store.SetFormUses(m)
}

func (c *counter) forgetUses(pick func(site string, last int64) bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.uses.cut(func(x use, _ string, v seen) bool { return pick(x.site, v.last) })
}
