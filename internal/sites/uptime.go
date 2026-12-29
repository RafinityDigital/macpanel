package sites

import (
	"context"
	"log"
	"maps"
	"net/http"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// The history of every site: a check a minute, added up per hour, and a list of outages. A site is up or down here exactly when the Website page and the
// alerts say so (SiteRow.Failing). What was not checked is missing instead of up or down: a paused site, maintenance mode, a site that waits for a Docker that
// was stopped, and the time when the panel or the Mac was off.

const (
	uptimeEvery  = time.Minute
	uptimeAtOnce = 8               // checks at the same time
	uptimeNear   = 30              // seconds; two checks this close see the same moment
	uptimeGap    = 180             // seconds; nothing is known about a longer time between two checks
	uptimeSave   = 5 * time.Minute // the numbers are written this often, those of a site that is down every minute
	uptimeTidy   = 6 * time.Hour
	uptimeDays   = 90
	hourSeconds  = 3600
	hourChecks   = 30 // fewer checks than this and the hour counts as not recorded
	outagesShown = 20
)

type watch struct {
	at    int64 // the last check that counted
	first int64 // a failure that is not an outage yet
	code  int
	out   *store.Outage
}

type uptimeState struct {
	mu     sync.Mutex
	loaded bool
	sites  map[string]*watch
	hours  map[store.SiteTime]store.Checks // not written yet
	dirty  map[store.SiteTime]store.Outage // by site and start, not written yet
	gone   map[string]time.Time            // when a site was removed: a check that was on its way is about the old one
	saved  time.Time
	tidied time.Time
}

func uptimeOf(a *core.App) *uptimeState { return core.Local[uptimeState](a, "uptime") }

// load continues where the panel stopped. An outage does not go on over the time in which nobody looked.
func (u *uptimeState) load(a *core.App) error {
	if u.loaded {
		return nil
	}
	now := a.Now().Unix()
	open, err := a.Store.ResumeOutages(now-uptimeGap, now)
	if err != nil {
		return err
	}
	u.sites, u.hours, u.dirty = map[string]*watch{}, map[store.SiteTime]store.Checks{}, map[store.SiteTime]store.Outage{}
	if u.gone == nil {
		u.gone = map[string]time.Time{}
	}
	for _, o := range open {
		u.sites[o.Site] = &watch{at: o.Last, out: &o}
	}
	u.loaded, u.saved = true, a.Now()
	return nil
}

func (u *uptimeState) mark(o *store.Outage) {
	u.dirty[store.SiteTime{Site: o.Site, T: o.Start}] = *o
}

// leave: from here on nothing is known about the site.
func (u *uptimeState) leave(name string) {
	w := u.sites[name]
	if w == nil {
		return
	}
	if w.out != nil {
		w.out.Back = store.OutageLost
		u.mark(w.out)
	}
	delete(u.sites, name)
}

// add counts one check. A single failure is counted, but it is no outage: nginx may have been reloading.
func (u *uptimeState) add(name string, failed bool, code, ms int, at int64) {
	w := u.sites[name]
	if w != nil && (at-w.at > uptimeGap || w.at-at > uptimeGap) {
		u.leave(name)
		w = nil
	}
	if w == nil {
		w = &watch{}
		u.sites[name] = w
	} else if at-w.at < uptimeNear {
		return
	}
	w.at = at
	k := store.SiteTime{Site: name, T: at - at%hourSeconds}
	c := u.hours[k]
	defer func() { u.hours[k] = c }()
	if !failed {
		c.OK++
		c.MS += int64(ms)
		if w.out != nil {
			w.out.Back = at
			u.mark(w.out)
		}
		w.first, w.out = 0, nil
		return
	}
	c.Fail++
	switch {
	case w.out != nil:
		w.out.Last = at
	case w.first > 0:
		w.out = &store.Outage{Site: name, Start: w.first, Last: at, Code: w.code}
	default:
		w.first, w.code = at, code
		return
	}
	u.mark(w.out)
}

// save writes the outages that changed, together with the numbers of their sites so that the two always agree, and the numbers of all sites when all is set.
// What could not be written stays for the next time.
func (u *uptimeState) save(a *core.App, all bool) error {
	down := map[string]bool{}
	for k := range u.dirty {
		down[k.Site] = true
	}
	hours := map[store.SiteTime]store.Checks{}
	for k, c := range u.hours {
		if all || down[k.Site] {
			hours[k] = c
		}
	}
	if err := a.Store.SaveUptime(hours, slices.Collect(maps.Values(u.dirty))); err != nil {
		return err
	}
	clear(u.dirty)
	for k := range hours {
		delete(u.hours, k)
	}
	if all {
		u.saved = a.Now()
	}
	return nil
}

func (u *uptimeState) forget(a *core.App, name string) {
	delete(u.sites, name)
	for k := range u.hours {
		if k.Site == name {
			delete(u.hours, k)
		}
	}
	for k := range u.dirty {
		if k.Site == name {
			delete(u.dirty, k)
		}
	}
	a.Store.ForgetUptime(name)
}

func forgetUptime(a *core.App, name string) {
	u := uptimeOf(a)
	u.mu.Lock()
	defer u.mu.Unlock()
	if u.gone == nil {
		u.gone = map[string]time.Time{}
	}
	u.gone[name] = a.Now()
	u.forget(a, name)
}

// uptimeTick checks every site once. docker tells whether Docker is stopped, and whether that is known at all.
func uptimeTick(ctx context.Context, a *core.App, docker func() (stopped, known bool)) {
	if a.ProbeAddr == "" {
		return
	}
	rows := siteRows(a)
	got := probeAll(ctx, a, rows, probeFresh, uptimeAtOnce)
	if ctx.Err() != nil {
		return
	}
	var owners map[string]string
	var stopped, known, asked bool
	skip := make([]bool, len(rows))
	for i := range rows {
		s := &rows[i]
		s.HTTP, s.MS = got[i].code, got[i].ms
		if s.Mode != "proxy" || !s.Failing(true) {
			continue
		}
		if owners == nil {
			owners = core.ComposePortOwners(a.Wwwroot)
		}
		if s.Project(owners) == "" {
			continue
		}
		if !asked {
			stopped, known = docker()
			asked = true
		}
		if stopped {
			s.Enabled = false // not down: it waits
		}
		skip[i] = !known
	}

	u := uptimeOf(a)
	u.mu.Lock()
	defer u.mu.Unlock()
	if u.load(a) != nil {
		return
	}
	here := map[string]bool{}
	for i := range rows {
		s, p := &rows[i], got[i]
		here[s.Name] = true
		switch {
		case !s.Enabled || s.Maint:
			u.leave(s.Name)
		case skip[i] || p.at.IsZero() || !p.at.After(u.gone[s.Name]):
		default:
			u.add(s.Name, s.Failing(true), s.HTTP, s.MS, p.at.Unix())
		}
	}
	for name := range u.sites {
		if !here[name] {
			u.leave(name)
		}
	}
	now := a.Now()
	since := between(u.saved, now)
	if err := u.save(a, since >= uptimeSave || since < 0); err != nil {
		log.Printf("riwayat situs tidak tersimpan: %v", err)
		return
	}
	if d := between(u.tidied, now); d < 0 || d > uptimeTidy {
		u.tidied = now
		u.tidy(a, here)
	}
}

// tidy drops what is too old, and sites that were removed in the terminal. An empty list of sites is more likely a folder that cannot be read.
func (u *uptimeState) tidy(a *core.App, here map[string]bool) {
	a.Store.PruneUptime(a.Now().AddDate(0, 0, -uptimeDays).Unix())
	names, err := a.Store.UptimeSites()
	if err != nil || len(here) == 0 {
		return
	}
	for _, name := range names {
		if !here[name] {
			u.forget(a, name)
		}
	}
}

// RunUptime checks once a minute, one round at a time: a round that takes longer delays the next one. The first round waits a minute, because after a start of
// the Mac the sites start together with the panel.
func RunUptime(ctx context.Context, a *core.App, docker func() (stopped, known bool)) {
	tk := time.NewTicker(uptimeEvery)
	defer tk.Stop()
	for {
		select {
		case <-ctx.Done():
			u := uptimeOf(a)
			u.mu.Lock()
			defer u.mu.Unlock()
			if u.loaded {
				_ = u.save(a, true)
			}
			return
		case <-tk.C:
			uptimeTick(ctx, a, docker)
		}
	}
}

type uptimeBar struct {
	T    int64    `json:"t"`
	Pct  *float64 `json:"pct"` // null = not recorded
	OK   int64    `json:"ok"`
	Fail int64    `json:"fail"`
}

type uptimeView struct {
	Days    int            `json:"days"`
	Pct     *float64       `json:"pct"`
	MS      *int64         `json:"ms"` // of the checks that went well
	OK      int64          `json:"ok"`
	Fail    int64          `json:"fail"`
	First   int64          `json:"first"`   // the first hour that was ever recorded, 0 = none
	Missing int            `json:"missing"` // hours of the period that were not recorded
	Bars    []uptimeBar    `json:"bars"`
	Outages []store.Outage `json:"outages"`
	Total   int            `json:"outages_total"`
}

// share is rounded down to two decimals: 100 only without a failure, and 0 only without a success.
func share(c store.Checks) *float64 {
	n := c.OK + c.Fail
	if n == 0 {
		return nil
	}
	x := c.OK * 10000 / n
	if x == 0 && c.OK > 0 {
		x = 1
	}
	p := float64(x) / 100
	return &p
}

func meanMS(c store.Checks) *int64 {
	if c.OK == 0 {
		return nil
	}
	m := (c.MS + c.OK/2) / c.OK
	return &m
}

func sum(a, b store.Checks) store.Checks {
	return store.Checks{OK: a.OK + b.OK, Fail: a.Fail + b.Fail, MS: a.MS + b.MS}
}

// uptimeStarts: the start of every bar. One day is the last 24 hours by the hour, anything longer goes by the day of the calendar and ends today.
func uptimeStarts(days int, now time.Time) []int64 {
	out := []int64{}
	if days == 1 {
		h := now.Unix() - now.Unix()%hourSeconds
		for i := int64(23); i >= 0; i-- {
			out = append(out, h-i*hourSeconds)
		}
		return out
	}
	for i := days - 1; i >= 0; i-- {
		out = append(out, time.Date(now.Year(), now.Month(), now.Day()-i, 0, 0, 0, 0, now.Location()).Unix())
	}
	return out
}

func uptimeReport(hours []store.HourChecks, days int, first int64, now time.Time) uptimeView {
	starts := uptimeStarts(days, now)
	v, all, per, at := uptimeView{Days: days, First: first, Bars: []uptimeBar{}, Outages: []store.Outage{}}, store.Checks{}, make([]store.Checks, len(starts)), map[int64]int64{}
	for _, h := range hours {
		i, exact := slices.BinarySearch(starts, h.T)
		if !exact {
			i--
		}
		if i < 0 {
			continue
		}
		per[i], all = sum(per[i], h.Checks), sum(all, h.Checks)
		at[h.T] = h.OK + h.Fail
	}
	for i, c := range per {
		v.Bars = append(v.Bars, uptimeBar{T: starts[i], Pct: share(c), OK: c.OK, Fail: c.Fail})
	}
	v.Pct, v.MS, v.OK, v.Fail = share(all), meanMS(all), all.OK, all.Fail
	if first > 0 { // the hour in which it began is not complete
		from := (max(starts[0], first+hourSeconds) + hourSeconds - 1) / hourSeconds * hourSeconds
		for h := from; h+hourSeconds <= now.Unix(); h += hourSeconds {
			if at[h] < hourChecks {
				v.Missing++
			}
		}
	}
	return v
}

// uptimeDaysOf reads ?days=, and writes what is still in memory so that the answer is complete.
func uptimeDaysOf(a *core.App, w http.ResponseWriter, r *http.Request) (int, bool) {
	q := r.URL.Query().Get("days")
	n, err := strconv.Atoi(q)
	if q == "" {
		n, err = 7, nil
	}
	if err != nil || !slices.Contains([]int{1, 7, 30, uptimeDays}, n) {
		core.WriteError(w, 400, "days: 1, 7, 30, atau 90")
		return 0, false
	}
	u := uptimeOf(a)
	u.mu.Lock()
	defer u.mu.Unlock()
	if u.load(a) == nil {
		_ = u.save(a, true) // a full disk: the answer misses the last minutes
	}
	return n, true
}

// Uptime: GET /api/sites/{name}/uptime?days=1|7|30|90.
func Uptime(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteParam(w, r, false)
	if !ok {
		return
	}
	days, ok := uptimeDaysOf(a, w, r)
	if !ok {
		return
	}
	now := a.Now()
	from := uptimeStarts(days, now)[0]
	hours, err := a.Store.Uptime(name, from, now.Unix())
	list, n, err2 := a.Store.Outages(name, from, now.Unix(), outagesShown)
	if err != nil || err2 != nil {
		core.WriteError(w, 500, "gagal membaca statistik")
		return
	}
	v := uptimeReport(hours, days, a.Store.UptimeSince(name), now)
	v.Outages, v.Total = list, n
	core.WriteJSON(w, 200, v)
}

type uptimeRow struct {
	Site    string   `json:"site"`
	Pct     *float64 `json:"pct"`
	MS      *int64   `json:"ms"`
	OK      int64    `json:"ok"`
	Fail    int64    `json:"fail"`
	Outages int      `json:"outages"`
}

// Uptimes: GET /api/uptime?days=1|7|30|90, one row per site that this account sees and that has something recorded.
func Uptimes(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	days, ok := uptimeDaysOf(a, w, r)
	if !ok {
		return
	}
	now := a.Now()
	from := uptimeStarts(days, now)[0]
	sums, err := a.Store.UptimeSums(from, now.Unix())
	outs, err2 := a.Store.OutageSums(from, now.Unix())
	if err != nil || err2 != nil {
		core.WriteError(w, 500, "gagal membaca statistik")
		return
	}
	count := map[string]int{}
	for _, o := range outs {
		count[o.Site] = o.N
	}
	rows := []uptimeRow{}
	for name, c := range sums {
		if core.SeesSite(ss, name) {
			rows = append(rows, uptimeRow{Site: name, Pct: share(c), MS: meanMS(c), OK: c.OK, Fail: c.Fail, Outages: count[name]})
		}
	}
	slices.SortFunc(rows, func(x, y uptimeRow) int { return strings.Compare(x.Site, y.Site) })
	core.WriteJSON(w, 200, map[string]any{"days": days, "sites": rows})
}
