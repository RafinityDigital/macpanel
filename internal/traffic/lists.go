package traffic

import (
	"context"
	"log"
	"net/http"
	"slices"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Addresses that others know as bad are refused before they try anything. `macpanel waf lists` downloads the lists and gives them to nginx; the panel asks it now
// and then whether one is due, and says so when a list got too old.

const (
	listsEvery = 30 * time.Minute
	listsLimit = 5 * time.Minute // for the downloads and for nginx
)

// listNames: every source that there is, in the order in which they are shown.
var listNames = []struct{ id, name string }{{"spamhaus", "Spamhaus DROP"}, {"cins", "CINS Army"}}

// listSource: Stale = the last good download is days ago, Dropped = so long ago that the addresses are no longer refused.
type listSource struct {
	ID      string `json:"id"`
	Used    bool   `json:"used"`
	Count   int64  `json:"count"`
	Fetched int64  `json:"fetched"`
	Issued  int64  `json:"issued"`
	Stale   bool   `json:"stale"`
	Dropped bool   `json:"dropped"`
	Error   string `json:"error"`
	Tried   int64  `json:"tried"`
	Credit  string `json:"credit"`
}

type listsStatus struct {
	On      bool         `json:"on"`
	Sources []listSource `json:"sources"`
	Next    int64        `json:"next"`
}

type listsWatch struct {
	run  sync.Mutex // one look at a time
	next time.Time
	why  string // the last failure, said once

	mu    sync.Mutex // the fields below
	known bool
	last  listsStatus
}

func listsOf(a *core.App) *listsWatch { return core.Local[listsWatch](a, "lists") }

// read asks the CLI and remembers the answer. false: nothing is known.
func (x *listsWatch) read(a *core.App) (listsStatus, bool) {
	var l core.Lenient[listsStatus]
	_, ok := a.LabData([]string{"waf", "lists", "status", "--json"}, 30*time.Second, &l)
	s := listsStatus{On: l.V.On, Next: max(l.V.Next, 0), Sources: []listSource{}}
	for _, n := range listNames {
		y := listSource{ID: n.id}
		if i := slices.IndexFunc(l.V.Sources, func(z listSource) bool { return z.ID == n.id }); i >= 0 {
			y = l.V.Sources[i]
		}
		y.Count, y.Fetched, y.Issued, y.Tried = max(y.Count, 0), max(y.Fetched, 0), max(y.Issued, 0), max(y.Tried, 0)
		y.Error, y.Credit = clip(core.Scrub(y.Error), 300), clip(y.Credit, 200)
		s.Sources = append(s.Sources, y)
	}
	x.mu.Lock()
	defer x.mu.Unlock()
	if x.known = ok; ok {
		x.last = s
	}
	return s, ok
}

// listsOff: it is certain that nobody is refused because of a list.
func listsOff(a *core.App) bool {
	x := listsOf(a)
	x.mu.Lock()
	defer x.mu.Unlock()
	return x.known && !x.last.On
}

// ListsNews: the lists in use that could not be renewed for days, and those that are no longer used because of that. known: false while nothing can be said.
func ListsNews(a *core.App) (stale, dropped []string, known bool) {
	x := listsOf(a)
	x.mu.Lock()
	defer x.mu.Unlock()
	for i, s := range x.last.Sources {
		switch {
		case !x.last.On || !s.Used:
		case s.Dropped:
			dropped = append(dropped, listNames[i].name)
		case s.Stale:
			stale = append(stale, listNames[i].name)
		}
	}
	return stale, dropped, x.known
}

// Lists: GET /api/waf/lists.
func Lists(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	s, ok := listsOf(a).read(a)
	if !ok {
		core.WriteError(w, 502, "gagal membaca daftar alamat jahat")
		return
	}
	core.WriteJSON(w, 200, s)
}

// startLists runs as a job: a download can take a minute. It does not wait behind a long action, like the block list itself.
func startLists(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, action, detail string, args []string) {
	core.RespondAsync(w, a.StartUrgent(ss, a.ClientIP(r), action, detail, args, "", func() { listsOf(a).read(a) }))
}

// ListsSet: POST /api/waf/lists {on, sources}. Switching it on downloads the lists first. Switching it off deletes what was downloaded.
func ListsSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		On      *bool    `json:"on"`
		Sources []string `json:"sources"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	pick := []string{}
	for _, n := range listNames {
		if slices.Contains(in.Sources, n.id) {
			pick = append(pick, n.id)
		}
	}
	known := func(s string) bool { return slices.Contains(pick, s) }
	if in.Sources != nil && len(pick) == 0 || slices.ContainsFunc(in.Sources, func(s string) bool { return !known(s) }) {
		core.WriteError(w, 400, "sumber daftar: spamhaus, cins, atau keduanya")
		return
	}
	args, detail := []string{"waf", "lists", "set"}, "sources"
	if in.On != nil {
		detail = map[bool]string{true: "on", false: "off"}[*in.On]
		args = append(args, "--"+detail)
	}
	if len(pick) > 0 {
		list := strings.Join(pick, ",")
		args = append(args, "--sources", list)
		if detail != "off" {
			detail += " " + list
		}
	}
	if len(args) == 3 {
		core.WriteError(w, 400, "tidak ada yang diubah")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	startLists(a, w, r, ss, "waf_lists", detail, args)
}

// ListsUpdate: POST /api/waf/lists/update. No setting changes, so there is no step-up; the CLI refuses when the last download was less than an hour ago.
func ListsUpdate(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	startLists(a, w, r, ss, "waf_lists_update", "", []string{"waf", "lists", "update"})
}

// ListsTick has the lists renewed that are due. It never takes Mu: a slow download must not hold up what the owner does. The CLI has a lock of its own around
// these files.
func ListsTick(a *core.App, now time.Time) {
	x := listsOf(a)
	x.run.Lock()
	defer x.run.Unlock()
	if now.Before(x.next) {
		return
	}
	x.next = now.Add(listsEvery)
	why := ""
	if res := a.RunLabTimeout([]string{"waf", "lists", "update", "--due"}, "", listsLimit); res.Code != 0 {
		if why = whyNot(res); why != x.why { // said once; the page shows it as well
			log.Printf("daftar alamat jahat tidak bisa diperbarui: %v", why)
		}
	}
	x.why = why
	x.read(a)
}

func runLists(ctx context.Context, a *core.App) {
	tk := time.NewTicker(time.Minute) // and not listsEvery: a Mac that slept is behind
	defer tk.Stop()
	for {
		ListsTick(a, a.Now())
		select {
		case <-ctx.Done():
			return
		case <-tk.C:
		}
	}
}
