package traffic

import (
	"cmp"
	"encoding/json"
	"errors"
	"log"
	"os"
	"slices"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// The automatic blocking: whoever the counter finds over the limit is given to `macpanel waf auto ban`, which knows who may never be blocked and writes the
// list for nginx. What is in effect is only in the file of the CLI. The history here follows that file, so it also knows what was done in the terminal.

const (
	banMinutes  = 60
	banAgain    = 24 * 60 // minutes, for who was blocked in the last againDays as well
	againDays   = 7
	maxGuardGap = 5 * time.Minute  // between two tries when the CLI keeps failing
	guardQuiet  = time.Minute      // a delay shorter than this is not worth a word
	homeGap     = 15 * time.Minute // between two questions about the address of the home
	homeLimit   = 20 * time.Second // the CLI itself stops waiting for an answer after five

	keyGuardSeen = "guard_seen" // JSON: guardSeen
)

var (
	errDamaged = errors.New("pengaturan WAF rusak, jadi blokir otomatis menunggu. Simpan satu pengaturan WAF untuk memperbaikinya") // the same words as the CLI
	errFull    = errors.New("daftar blokir otomatis sudah penuh, jadi alamat baru menunggu sampai ada yang habis waktunya")
	errFailed  = errors.New("daftar blokir otomatis tidak bisa diperbarui")
)

// refused: the reason that the CLI gave.
func refused(res core.Result) error {
	if why := core.LabWhy(res.Out); why != "" {
		return errors.New(why)
	}
	return errFailed
}

type guardState struct {
	once  sync.Once
	count *counter
	file  sync.Mutex // held while the list of the CLI is changed or compared with the history

	mu    sync.Mutex // the fields below
	since time.Time  // the list has to change and could not since then; zero = nothing is waiting
	why   string
	next  time.Time // not before this again
	gap   time.Duration

	asking  sync.Mutex // the fields below; held while Cloudflare is asked
	askNext time.Time
	askWhy  string // why the last question failed
}

func guardOf(a *core.App) *guardState {
	x := core.Local[guardState](a, "guard")
	x.once.Do(func() { x.count = newCounter() })
	return x
}

func (x *guardState) done() {
	x.mu.Lock()
	defer x.mu.Unlock()
	x.since, x.why, x.next, x.gap = time.Time{}, "", time.Time{}, 0
}

// failed remembers since when the list cannot be changed. A failure of the CLI is tried again ever more slowly: each try checks the whole config of nginx.
func (x *guardState) failed(now time.Time, err error) {
	x.mu.Lock()
	defer x.mu.Unlock()
	if x.since.IsZero() {
		x.since = now
	}
	if x.why != err.Error() {
		log.Printf("blokir otomatis: %v", err)
	}
	x.why = err.Error()
	x.gap = min(max(2*x.gap, 2*every), maxGuardGap)
	x.next = now.Add(x.gap)
}

func (x *guardState) resting(now time.Time) bool {
	x.mu.Lock()
	defer x.mu.Unlock()
	return now.Before(x.next)
}

// GuardStuck: since when addresses wait to be blocked or let go, and why. Zero = nothing waits.
func GuardStuck(a *core.App) (time.Time, string) {
	x := guardOf(a)
	x.mu.Lock()
	defer x.mu.Unlock()
	return x.since, x.why
}

// GuardFlooded: more addresses showed signs of an attack lately than can be counted or blocked one by one. Then the number of blocks says nothing.
func GuardFlooded(a *core.App, within time.Duration) bool {
	x := guardOf(a)
	x.count.mu.Lock()
	lost := x.count.lost
	x.count.mu.Unlock()
	_, why := GuardStuck(a)
	return lost > a.Now().Add(-within).Unix() || why == errFull.Error()
}

// guard is one look at the counter, after every reading of the log.
func guard(a *core.App) {
	x, now := guardOf(a), a.Now()
	if !x.file.TryLock() { // the owner is changing the list
		return
	}
	defer x.file.Unlock()
	g, err := core.ReadGuard(a)
	if errors.Is(err, os.ErrNotExist) {
		return // never set up
	}
	if err == nil {
		x.follow(a, g, "", "", now)
		x.count.tidy(g.Limit, now.Unix())
		if !g.On {
			x.count.forget("")
			x.done()
			return
		}
	}
	left := x.settle(a, g, now)
	over := slices.ContainsFunc(g.Bans, func(b core.Ban) bool { return b.Until <= now.Unix() })
	if len(left) == 0 && !over {
		x.done()
		return
	}
	if x.resting(now) {
		return
	}
	// An update or a restore can hold Mu for hours, and an attacker does not wait. The CLI has a lock of its own around these files, so this may run next to it.
	if a.Mu.TryLock() {
		defer a.Mu.Unlock()
	}
	if len(left) == 0 { // a ban also drops what has run out
		if res := a.RunLab([]string{"waf", "auto", "tidy"}, ""); res.Code != 0 {
			x.failed(now, refused(res))
			return
		}
		x.done()
		return
	}
	if err := x.ban(a, left, now); err != nil {
		x.failed(now, err)
		return
	}
	x.done()
}

// lookHome lets the CLI find out which address this home has on the internet, so that a device at home that opens a public address is not blocked. Nobody is asked
// while no site is open. It changes no setting of the owner, so it holds neither the lock of the panel nor the one of the list, and leaves no trace in the audit log.
func lookHome(a *core.App) {
	x := guardOf(a)
	if !x.asking.TryLock() {
		return
	}
	defer x.asking.Unlock()
	now := a.Now()
	g, err := core.ReadGuard(a)
	if err != nil || !g.On || !g.Home.On || g.Urgent.Level == "cut" || now.Before(x.askNext) || !core.PublicOpen(a) {
		return
	}
	if at := time.Unix(g.Home.At, 0).Add(homeGap); now.Before(at) { // before the panel was started again, or by a block
		x.askNext = at
		return
	}
	x.askNext = now.Add(homeGap)
	why := ""
	if res := a.RunLabTimeout([]string{"waf", "auto", "look"}, "", homeLimit); res.Code != 0 {
		why = refused(res).Error()
	}
	if why != "" && why != x.askWhy {
		log.Printf("alamat internet rumah: %s", why)
	}
	x.askWhy = why
}

// lookHomeNow is for the owner, who has just turned something on and is looking at the page.
func lookHomeNow(a *core.App) {
	x := guardOf(a)
	x.asking.Lock()
	x.askNext = time.Time{}
	x.asking.Unlock()
	lookHome(a)
}

// ban sends everybody in one go, so that nginx reloads once. The error is why somebody is still waiting.
func (x *guardState) ban(a *core.App, list []suspect, now time.Time) error {
	type order struct {
		IP      string   `json:"ip"`
		Minutes int      `json:"minutes"`
		Again   bool     `json:"again"`
		Why     string   `json:"why"`
		Sites   []string `json:"sites"`
	}
	in := []order{}
	for _, s := range list {
		why, sites, _ := s.sum()
		o := order{IP: s.key, Minutes: banMinutes, Why: why, Sites: sites}
		if a.Store.GuardRepeated(s.key, now.Unix()-againDays*24*3600) {
			o.Minutes, o.Again = banAgain, true
		}
		in = append(in, o)
	}
	raw, err := json.Marshal(in)
	if err != nil {
		return err
	}
	res := a.RunLab([]string{"waf", "auto", "ban"}, string(raw))
	var out struct {
		Skipped []struct{ IP, Why string }
	}
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &out) {
		return refused(res)
	}
	full := false
	for _, s := range out.Skipped {
		if s.Why == "full" {
			full = true
		} else {
			x.count.ignore(core.BanKey(s.IP), now.Unix())
		}
	}
	g, err := core.ReadGuard(a)
	switch left := x.settle(a, g, now); {
	case err != nil:
		return errFailed
	case len(left) == 0:
		return nil
	case full:
		return errFull
	}
	return errFailed // it said yes, but the block is not there
}

// settle writes down the blocks that are in effect now, and returns who still has to be blocked. Going by the file and not by the answer of the CLI keeps the
// history right when that answer was lost, for example because it took too long.
func (x *guardState) settle(a *core.App, g core.Guard, now time.Time) []suspect {
	left, keys, list := []suspect{}, []string{}, []store.GuardEvent{}
	waiting := x.count.waiting()
	if len(waiting) == 0 {
		return left
	}
	bans := map[string]core.Ban{}
	for _, b := range g.Bans {
		if b.Until > now.Unix() {
			bans[b.IP] = b
		}
	}
	open, err := a.Store.GuardOpen(now.Unix())
	known := map[string]bool{}
	for _, e := range open {
		known[e.IP] = true
	}
	for _, s := range waiting {
		b, ok := bans[s.key]
		if !ok {
			left = append(left, s)
			continue
		}
		keys = append(keys, s.key)
		if known[s.key] {
			continue
		}
		why, sites, signs := s.sum()
		list = append(list, store.GuardEvent{T: now.Unix(), Kind: map[bool]string{false: store.GuardBlock, true: store.GuardAgain}[b.Again], IP: s.key, CC: s.cc,
			Sites: sites, N: int64(len(s.signs)), Until: b.Until, Why: why, Signs: signs})
	}
	if err = errors.Join(err, a.Store.AddGuard(list...)); err != nil {
		log.Printf("riwayat blokir otomatis tidak tersimpan: %v", err) // the signs stay in memory, and the next round tries again
		return left
	}
	x.count.drop(keys...)
	return left
}

type guardSeen struct {
	On    bool   `json:"on"`
	Limit int    `json:"limit"`
	Level string `json:"level"`
}

// follow compares the file with the history: blocks that are gone before their time were lifted, and the switches may have changed. user and how come from the
// action that was just done; both are empty for what was done in the terminal.
func (x *guardState) follow(a *core.App, g core.Guard, user, how string, now time.Time) {
	open, err := a.Store.GuardOpen(now.Unix())
	if err != nil {
		return
	}
	if !g.On {
		how = "off" // the switch says it already, so these get no line of their own
	}
	there := map[string]bool{}
	for _, b := range g.Bans {
		there[b.IP] = true
	}
	for _, e := range open {
		if there[e.IP] {
			continue
		}
		why := how
		if user == "" && g.On && e.IP == g.Home.IP {
			why = "home" // the CLI let it in when it found out who that is
		}
		if err := a.Store.EndGuard([]int64{e.ID}, user, why, now.Unix()); err != nil {
			return
		}
		x.count.drop(e.IP)
	}
	seen, was := guardSeen{g.On, g.Limit, g.Urgent.Level}, guardSeen{}
	b, err := json.Marshal(seen)
	old := a.Store.Setting(keyGuardSeen, "")
	if err != nil || string(b) == old {
		return
	}
	if json.Unmarshal([]byte(old), &was) == nil { // nothing to compare with the first time
		list := []store.GuardEvent{}
		switch {
		case seen.On != was.On:
			list = append(list, store.GuardEvent{T: now.Unix(), Kind: map[bool]string{true: "auto_on", false: "auto_off"}[seen.On], N: int64(seen.Limit), User: user})
		case seen.Limit != was.Limit:
			list = append(list, store.GuardEvent{T: now.Unix(), Kind: "limit", N: int64(seen.Limit), User: user})
		}
		if seen.Level != was.Level {
			e := store.GuardEvent{T: now.Unix(), Kind: cmp.Or(seen.Level, "normal"), User: a.Store.LastActor("public_emergency", cmp.Or(seen.Level, "off"), now.Unix()-3600)}
			if at := g.Urgent.At; at <= now.Unix() && at > now.Unix()-24*3600 {
				e.T = at
			}
			list = append(list, e)
		}
		if a.Store.AddGuard(list...) != nil {
			return
		}
	}
	_ = a.Store.SetSetting(keyGuardSeen, string(b))
}

// guarded runs an action of the owner on the lists of the WAF and writes down which blocks it lifted. Like the blocking itself it does not wait for a long job:
// whoever was blocked by mistake must not stay out until an update is done.
func guarded(a *core.App, user, how string, args []string) core.Result {
	x := guardOf(a)
	x.file.Lock()
	defer x.file.Unlock()
	res := a.MutateSoon(args, "")
	if g, err := core.ReadGuard(a); err == nil && res.Code == 0 {
		x.follow(a, g, user, how, a.Now())
	}
	return res
}

type banRow struct {
	core.Ban
	CC string `json:"cc"`
	N  int64  `json:"n"`
}

type autoView struct {
	On    bool      `json:"on"`
	Limit int       `json:"limit"`
	Bans  []banRow  `json:"bans"`
	Home  core.Home `json:"home"`
	Error string    `json:"error"`
}

// autoOf: what is blocked now, as nginx has it, with what the history knows about it.
func autoOf(a *core.App) (autoView, core.Urgent) {
	now := a.Now()
	g, err := core.ReadGuard(a)
	v := autoView{On: g.On, Limit: g.Limit, Bans: []banRow{}, Home: g.Home}
	usual := autoView{On: true, Limit: core.GuardLimits[1], Bans: v.Bans, Home: core.Home{On: true, Why: "never"}}
	switch since, why := GuardStuck(a); {
	case errors.Is(err, os.ErrNotExist):
		return usual, g.Urgent
	case err != nil:
		usual.Error = errDamaged.Error()
		return usual, g.Urgent
	case !since.IsZero() && now.Sub(since) >= guardQuiet:
		v.Error = why
	}
	known := map[string]store.GuardEvent{}
	open, _ := a.Store.GuardOpen(now.Unix() - 3600) // also what ran out just now and is still in the list
	for _, e := range open {
		known[e.IP] = e
	}
	for _, b := range g.Bans {
		e := known[b.IP]
		v.Bans = append(v.Bans, banRow{Ban: b, CC: e.CC, N: e.N})
	}
	slices.SortStableFunc(v.Bans, func(x, y banRow) int { return cmp.Compare(y.At, x.At) })
	return v, g.Urgent
}
