package traffic

import (
	"cmp"
	"log"
	"net/http"
	"regexp"
	"slices"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// While a site is under attack, nginx shows visitors from the internet a page that checks their browser before the site opens, and limits how fast each of them may
// ask. `macpanel public attack` switches that on and off and nginx ends it by itself; the panel clears what has run out, and watches the program that signs the passes.

const (
	checkSample = 50 // one line of the log stands for this many requests that were held
	attackLook  = time.Minute
	attackRetry = 5 * time.Minute // between two tries to clear what has run out
	attackLong  = 24 * time.Hour  // on until the owner ends it: after this long the owner is reminded
	maxFree     = 50
)

var (
	attackTimes = []string{"1h", "6h", "24h", "manual"}
	freeRE      = regexp.MustCompile(`^/[\p{L}\p{N}._~@:+=&!%()\[\]/-]{1,199}$`)
)

// attackSite: Since 0 = off, Until 0 = until the owner ends it. Page: visitors see the check page; false while it is on = only the limit on the speed works. Asked and
// Passed are null while the program does not answer.
type attackSite struct {
	Site   string   `json:"site"`
	Public bool     `json:"public"`
	On     bool     `json:"on"`
	Since  int64    `json:"since"`
	Until  int64    `json:"until"`
	Page   bool     `json:"page"`
	Free   []string `json:"free"`
	Asked  *int64   `json:"asked"`
	Passed *int64   `json:"passed"`
}

func (x *attackSite) over(now int64) bool { return x.Since > 0 && x.Until > 0 && x.Until <= now }

// attackStatus: Down > 0 = the program has not answered since then, so only the limit on the speed holds anybody back.
type attackStatus struct {
	Down  int64        `json:"down"`
	Why   string       `json:"why"`
	Sites []attackSite `json:"sites"`
}

func (s *attackStatus) on() bool {
	return slices.ContainsFunc(s.Sites, func(x attackSite) bool { return x.On })
}

// readAttack asks the CLI about one site, or ("") all of them. false: nothing is known.
func readAttack(a *core.App, site string) (attackStatus, bool) {
	args := []string{"public", "attack", "status", "--json"}
	if site != "" {
		args = slices.Insert(args, 3, site)
	}
	var l core.Lenient[attackStatus]
	if _, ok := a.LabData(args, 30*time.Second, &l); !ok {
		return attackStatus{}, false
	}
	s, now := l.V, a.Now().Unix()
	switch s.Down = max(s.Down, 0); {
	case s.Down == 0:
		s.Why = ""
	case !slices.Contains(bodyWhys, s.Why):
		s.Why = "stopped"
	}
	s.Sites = slices.DeleteFunc(whole(s.Sites), func(x attackSite) bool { return !core.SiteRE.MatchString(x.Site) })
	count := func(n *int64) *int64 {
		if n == nil || *n < 0 {
			return nil
		}
		return n
	}
	for i := range s.Sites {
		x := &s.Sites[i]
		x.Since, x.Until, x.Asked, x.Passed = max(x.Since, 0), max(x.Until, 0), count(x.Asked), count(x.Passed)
		x.On = x.On && x.Since > 0 && !x.over(now) // nginx has ended it already
		x.Free = slices.DeleteFunc(whole(x.Free), func(p string) bool { return !freeRE.MatchString(p) })
	}
	return s, true
}

// attackView: Held is about how many requests were held since then, in steps of checkSample; 0 = fewer than one step.
type attackView struct {
	attackSite
	Down int64  `json:"down"`
	Why  string `json:"why"`
	Held int64  `json:"held"`
}

// Attack: GET /api/sites/{name}/attack.
func Attack(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	s, ok := readAttack(a, name)
	if !ok {
		core.WriteError(w, 502, "gagal membaca mode Sedang diserang")
		return
	}
	v := attackView{attackSite: attackSite{Site: name, Free: []string{}}, Down: s.Down, Why: s.Why}
	if i := slices.IndexFunc(s.Sites, func(x attackSite) bool { return x.Site == name }); i >= 0 {
		v.attackSite = s.Sites[i]
	}
	if v.On {
		_ = Collect(a)
		q := &reader{s: a.Store}
		q.one(&v.Held, "SELECT COALESCE(SUM(n),0) FROM waf_held WHERE site=? AND t>=?", name, v.Since-v.Since%60)
		if q.err != nil {
			core.WriteError(w, 500, "gagal membaca statistik")
			return
		}
	}
	core.WriteJSON(w, 200, v)
}

// AttackSet: POST /api/sites/{name}/attack {on, for}. Switching it on again counts the time from now. Somebody whose site is flooded is in a hurry, so it does not
// wait behind a long job.
func AttackSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct {
		On  *bool  `json:"on"`
		For string `json:"for"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	switch {
	case in.On == nil:
		core.WriteError(w, 400, "tidak ada yang diubah")
		return
	case *in.On && !slices.Contains(attackTimes, in.For), !*in.On && in.For != "":
		core.WriteError(w, 400, "lama menyala: 1h, 6h, 24h, atau manual")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args, detail := []string{"public", "attack", "off", name}, "off "+name
	if *in.On {
		args, detail = []string{"public", "attack", "on", name, "--for", in.For}, in.For+" "+name
	}
	a.Record(w, ss, a.ClientIP(r), "public_attack", detail, a.MutateSoon(args, ""))
}

// AttackFree: POST /api/sites/{name}/attack/free {pages}. The whole list of addresses where nobody sees the page that checks the browser.
func AttackFree(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct{ Pages []string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	pages := []string{}
	for _, p := range in.Pages {
		switch {
		case p == "/":
			core.WriteError(w, 400, "alamat / mencakup seluruh situs, jadi tidak bisa dikecualikan")
			return
		case !freeRE.MatchString(p):
			core.WriteError(w, 400, "alamat yang dikecualikan: diawali /, paling banyak 200 huruf, tanpa spasi, koma, atau tanda ? # *")
			return
		case !slices.Contains(pages, p):
			pages = append(pages, p)
		}
	}
	switch {
	case in.Pages == nil:
		core.WriteError(w, 400, "tidak ada yang diubah")
		return
	case len(pages) > maxFree:
		core.WriteError(w, 400, "paling banyak 50 alamat yang dikecualikan")
		return
	case !a.RequireStepUp(w, ss):
		return
	}
	list := strings.Join(pages, ",")
	a.Record(w, ss, a.ClientIP(r), "public_attack_free", strings.TrimSpace(name+" "+clip(list, 200)), a.MutateSoon([]string{"public", "attack", "free", name, "--set=" + list}, ""))
}

// ---------- in the background ----------

type attackWatch struct {
	run  sync.Mutex // one look at a time
	next time.Time
	tidy time.Time // not before this again
	heal time.Time
	gen  uint64 // core.App.MutGen at the last look

	mu    sync.Mutex // the fields below
	known bool       // the last look was answered
	last  attackStatus
}

func attackOf(a *core.App) *attackWatch { return core.Local[attackWatch](a, "attack") }

// AttackNews: which sites were left on for more than a day, and whether only the limit on the speed works. known: false while nothing can be said.
func AttackNews(a *core.App) (long []string, down, known bool) {
	x := attackOf(a)
	x.mu.Lock()
	defer x.mu.Unlock()
	for _, s := range x.last.Sites {
		if s.On && s.Until == 0 && a.Now().Sub(time.Unix(s.Since, 0)) >= attackLong {
			long = append(long, s.Site)
		}
	}
	return long, x.last.Down > 0 && x.last.on(), x.known
}

// look asks once. What was known before stays when there is no answer.
func (x *attackWatch) look(a *core.App, now time.Time) attackStatus {
	s, ok := readAttack(a, "")
	x.mu.Lock()
	defer x.mu.Unlock()
	if x.known = ok; ok {
		x.last = s
	}
	switch x.next = now.Add(bodyIdle); {
	case ok && s.Down > 0:
		x.next = now.Add(bodyLook)
	case ok && s.on():
		x.next = now.Add(attackLook)
	}
	return x.last
}

// AttackTick follows the sites under attack. Nobody is asked while there are none, except once after the panel started and after each action.
func AttackTick(a *core.App, now time.Time) {
	x := attackOf(a)
	x.run.Lock()
	defer x.run.Unlock()
	used, running := bodyOf(a).signs()
	x.mu.Lock()
	s, known := x.last, x.known
	x.mu.Unlock()
	over := func(s attackStatus) bool {
		return !now.Before(x.tidy) && slices.ContainsFunc(s.Sites, func(y attackSite) bool { return y.over(now.Unix()) })
	}
	gen := a.MutGen.Load()
	if gen == x.gen && !over(s) && (now.Before(x.next) || known && !used && !s.on()) {
		return
	}
	x.gen = gen
	s = x.look(a, now)
	// As in guard: the CLI has a lock of its own around these files, so what has to be done does not wait for a long action.
	do := func(what string, args ...string) {
		if a.Mu.TryLock() {
			defer a.Mu.Unlock()
		}
		if res := a.RunLabTimeout(args, "", bodyHeal); res.Code != 0 {
			log.Printf("mode sedang diserang, %s: %s", what, whyNot(res))
		}
		s = x.look(a, now)
	}
	if over(s) {
		x.tidy = now.Add(attackRetry)
		do("yang sudah lewat waktunya belum dirapikan", "public", "attack", "_tidy")
	}
	// The program came back by itself. While it does not run, BodyTick is the one that starts it again.
	if s.Down > 0 && s.on() && running && !now.Before(x.heal) {
		x.heal = now.Add(attackLook)
		do("halaman pemeriksa belum dipasang lagi", "waf", "body", "_heal")
	}
}

// whyNot is for the log of the panel.
func whyNot(res core.Result) string { return cmp.Or(core.LabWhy(res.Out), "tanpa penjelasan") }

// signs: whether a site under attack uses the program, and whether it ran at the last look.
func (x *bodyWatch) signs() (used, running bool) {
	x.mu.Lock()
	defer x.mu.Unlock()
	return x.attack, x.running
}
