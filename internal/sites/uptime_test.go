package sites

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
	_ "time/tzdata"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

var wib = time.FixedZone("WIB", 7*3600)

// world: a panel with its own clock, and sites that answer with a code of their own (0 = no answer).
type world struct {
	*core.App
	t      *testing.T
	clock  atomic.Int64
	mu     sync.Mutex
	codes  map[string]int
	asked  atomic.Int64
	busy   atomic.Int64
	most   atomic.Int64
	slow   time.Duration
	docker func() (bool, bool)
	root   string
}

func newWorld(t *testing.T, sites ...string) *world {
	t.Helper()
	w := &world{t: t, codes: map[string]int{}, root: t.TempDir(), docker: func() (bool, bool) { return false, true }}
	s, err := store.OpenStore(filepath.Join(w.root, "db", "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = s.DB.Close() })
	w.App = &core.App{Store: s, TLD: "lab", ProbeAddr: "127.0.0.1:1", Now: func() time.Time { return time.Unix(0, w.clock.Load()).In(wib) }}
	core.Local[probeCache](w.App, "probes").ask = w.ask
	w.SitesDir, w.NginxDir, w.CertDir, w.Wwwroot = filepath.Join(w.root, "sites"), filepath.Join(w.root, "nginx"), filepath.Join(w.root, "certs"), filepath.Join(w.root, "www")
	w.set(time.Date(2026, 12, 29, 10, 0, 0, 0, wib))
	for _, name := range sites {
		w.file("sites/"+name+".conf", "server { root /x; }")
	}
	return w
}

func (w *world) ask(_ *core.App, host string) (int, int) {
	w.asked.Add(1)
	n := w.busy.Add(1)
	defer w.busy.Add(-1)
	for m := w.most.Load(); n > m && !w.most.CompareAndSwap(m, n); m = w.most.Load() {
	}
	time.Sleep(w.slow)
	name, _, _ := strings.Cut(host, ".")
	w.mu.Lock()
	defer w.mu.Unlock()
	if code, ok := w.codes[name]; ok {
		return code, 5
	}
	return 200, 5
}

func (w *world) set(t time.Time) { w.clock.Store(t.UnixNano()) }
func (w *world) answer(name string, code int) {
	w.mu.Lock()
	defer w.mu.Unlock()
	w.codes[name] = code
}

func (w *world) file(name, text string) {
	w.t.Helper()
	p := filepath.Join(w.root, name)
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		w.t.Fatal(err)
	}
	if err := os.WriteFile(p, []byte(text), 0o600); err != nil {
		w.t.Fatal(err)
	}
}

func (w *world) move(from, to string) {
	w.t.Helper()
	if err := os.Rename(filepath.Join(w.root, from), filepath.Join(w.root, to)); err != nil {
		w.t.Fatal(err)
	}
}

// minutes: n rounds, a minute apart; the clock moves on after each one.
func (w *world) minutes(n int) {
	for range n {
		uptimeTick(context.Background(), w.App, w.docker)
		w.clock.Add(int64(time.Minute))
	}
}

// restart: the same database, a new process.
func (w *world) restart() {
	old := w.App
	w.App = &core.App{Store: old.Store, TLD: old.TLD, ProbeAddr: old.ProbeAddr, Now: old.Now, SitesDir: old.SitesDir, NginxDir: old.NginxDir, CertDir: old.CertDir, Wwwroot: old.Wwwroot}
	core.Local[probeCache](w.App, "probes").ask = w.ask
}

func (w *world) read(name string, days int) uptimeView {
	w.t.Helper()
	r := httptest.NewRequest("GET", fmt.Sprintf("/x?days=%d", days), nil)
	r.SetPathValue("name", name)
	rec := httptest.NewRecorder()
	Uptime(w.App, rec, r, nil)
	var v uptimeView
	if rec.Code != 200 || json.Unmarshal(rec.Body.Bytes(), &v) != nil {
		w.t.Fatalf("%d %s", rec.Code, rec.Body)
	}
	return v
}

func at(hour, minute int) int64 { return time.Date(2026, 12, 29, hour, minute, 0, 0, wib).Unix() }

func TestACheckIsARequestToNginx(t *testing.T) {
	w := newWorld(t, "toko", "blog", "mati")
	srv := httptest.NewTLSServer(http.HandlerFunc(func(rw http.ResponseWriter, r *http.Request) {
		if r.UserAgent() != "panel-probe" { // the name that `macpanel waf` leaves out of the statistics
			t.Errorf("checked as %q", r.UserAgent())
		}
		switch r.Host {
		case "blog.lab":
			rw.WriteHeader(502)
		case "mati.lab":
			panic(http.ErrAbortHandler)
		}
	}))
	srv.Config.ErrorLog = log.New(io.Discard, "", 0)
	defer srv.Close()
	w.ProbeAddr = srv.Listener.Addr().String()
	core.Local[probeCache](w.App, "probes").ask = nil
	w.minutes(2)
	if v := w.read("toko", 1); v.OK != 2 || v.Fail != 0 {
		t.Errorf("%+v", v)
	}
	for name, code := range map[string]int{"blog": 502, "mati": 0} {
		if v := w.read(name, 1); v.Total != 1 || v.Outages[0].Code != code || v.MS != nil {
			t.Errorf("%s: %+v", name, v)
		}
	}
}

func TestOneFailureIsNoOutageAndTwoAre(t *testing.T) {
	w := newWorld(t, "toko")
	w.minutes(3)
	w.answer("toko", 0)
	w.minutes(1)
	w.answer("toko", 200)
	w.minutes(3)
	if v := w.read("toko", 1); v.OK != 6 || v.Fail != 1 || v.Total != 0 || *v.Pct != 85.71 {
		t.Fatalf("one failure while nginx reloads: %+v", v)
	}
	w.answer("toko", 502) // from 10:07
	w.minutes(1)
	w.answer("toko", 0)
	w.minutes(2)
	if v := w.read("toko", 1); v.Total != 1 || v.Outages[0] != (store.Outage{Start: at(10, 7), Last: at(10, 9), Code: 502}) {
		t.Fatalf("it starts at the first failure, with the reason of that one: %+v", v.Outages)
	}
	w.answer("toko", 404) // the site answers: the alerts do not call this down either
	w.minutes(1)
	if v := w.read("toko", 1); v.Outages[0].Back != at(10, 10) || v.Fail != 4 || v.OK != 7 {
		t.Fatalf("%+v", v)
	}
}

func TestWhatIsNotCounted(t *testing.T) {
	maint := func(w *world, on bool) {
		w.file("nginx/guard/guard.json", fmt.Sprintf(`{"pages":{"toko":{"maint":%v}}}`, on))
	}
	docker := func(w *world, stopped bool) { w.docker = func() (bool, bool) { return stopped, true } }
	hour := func(w *world) { w.minutes(60) }
	for name, c := range map[string]struct{ stop, during, start func(w *world) }{
		"paused":         {func(w *world) { w.move("sites/toko.conf", "sites/toko.conf.disabled") }, hour, func(w *world) { w.move("sites/toko.conf.disabled", "sites/toko.conf") }},
		"maintenance":    {func(w *world) { maint(w, true) }, hour, func(w *world) { maint(w, false) }},
		"docker stopped": {func(w *world) { docker(w, true) }, hour, func(w *world) { docker(w, false) }},
		"panel off":      {func(*world) {}, func(w *world) { w.clock.Add(int64(time.Hour)) }, (*world).restart},
		"Mac asleep":     {func(*world) {}, func(w *world) { w.clock.Add(int64(time.Hour)) }, func(*world) {}},
	} {
		w := newWorld(t, "lain")
		w.file("sites/toko.conf", "server { location / { proxy_pass http://127.0.0.1:8787; } }")
		w.file("www/app/compose.yml", `ports: ["127.0.0.1:8787:80"]`)
		w.minutes(5)
		w.answer("toko", 502)
		w.minutes(5) // 10:05 to 10:09
		c.stop(w)
		c.during(w)
		c.start(w)
		w.minutes(3) // from 11:10
		first := store.Outage{Start: at(10, 5), Last: at(10, 9), Back: store.OutageLost, Code: 502}
		second := store.Outage{Start: at(11, 10), Last: at(11, 12), Code: 502}
		if v := w.read("toko", 1); v.OK != 5 || v.Fail != 8 || v.Total != 2 || v.Outages[1] != first || v.Outages[0] != second {
			t.Errorf("%s: the outage must not go on over the time in which nobody looked: %+v", name, v)
		}
	}
}

func TestAFailureBeforeAPauseAndOneAfterItAreNotOneOutage(t *testing.T) {
	w := newWorld(t, "toko")
	w.answer("toko", 500)
	w.minutes(1)
	w.move("sites/toko.conf", "sites/toko.conf.disabled")
	w.minutes(1)
	w.move("sites/toko.conf.disabled", "sites/toko.conf")
	w.minutes(1)
	if v := w.read("toko", 1); v.Total != 0 || v.Fail != 2 {
		t.Errorf("%+v", v)
	}
}

func TestUnknownDockerStateIsNoVerdict(t *testing.T) {
	w := newWorld(t)
	w.file("sites/toko.conf", "server { location / { proxy_pass http://127.0.0.1:8787; } }")
	w.file("www/app/compose.yml", `ports: ["127.0.0.1:8787:80"]`)
	w.answer("toko", 502)
	w.minutes(3)
	w.docker = func() (bool, bool) { return false, false }
	w.minutes(1)
	w.docker = func() (bool, bool) { return false, true }
	w.minutes(1)
	if v := w.read("toko", 1); v.Fail != 4 || v.Total != 1 {
		t.Errorf("a list of services that cannot be read once must not split an outage: %+v", v)
	}
}

func TestAShortRestartOfThePanelDoesNotSplitAnOutage(t *testing.T) {
	w := newWorld(t, "toko")
	w.answer("toko", 503)
	w.minutes(8)
	w.restart()
	w.minutes(2)
	if v := w.read("toko", 1); v.Total != 1 || v.Outages[0] != (store.Outage{Start: at(10, 0), Last: at(10, 9), Code: 503}) {
		t.Errorf("%+v", v.Outages)
	}
}

func TestTheMacSleeps(t *testing.T) {
	w := newWorld(t, "toko")
	w.answer("toko", 0)
	w.minutes(3)
	w.clock.Add(int64(8 * time.Hour))
	w.answer("toko", 200)
	w.minutes(2)
	v := w.read("toko", 1)
	if v.Total != 1 || v.Outages[0].Back != store.OutageLost || v.Outages[0].Last != at(10, 2) || v.Missing != 7 {
		t.Errorf("%+v", v)
	}
	if b := v.Bars[len(v.Bars)-3]; b.Pct != nil {
		t.Errorf("an hour without a check has no percentage: %+v", b)
	}
}

func TestAClockThatGoesBack(t *testing.T) {
	w := newWorld(t, "toko")
	w.answer("toko", 0)
	w.minutes(5) // to 10:04
	w.set(time.Date(2026, 12, 29, 8, 30, 0, 0, wib))
	w.minutes(3)
	v := w.read("toko", 1)
	if v.Fail != 3 || v.Total != 1 || v.Outages[0].Start != at(8, 30) {
		t.Errorf("what lies ahead of the clock is not shown: %+v", v)
	}
	w.set(time.Date(2026, 12, 29, 10, 30, 0, 0, wib))
	v = w.read("toko", 1)
	if v.Fail != 8 || v.Total != 2 || v.Outages[0].Back != store.OutageLost || v.Outages[0].Last != at(10, 4) || v.Outages[0].Start > v.Outages[0].Last {
		t.Errorf("%+v", v)
	}
	w.set(time.Date(2026, 12, 29, 10, 29, 50, 0, wib)) // a small correction is no gap
	w.minutes(1)
	w.set(time.Date(2026, 12, 29, 10, 30, 45, 0, wib))
	w.minutes(1)
	if v = w.read("toko", 1); v.Outages[0].Start != time.Date(2026, 12, 29, 10, 29, 50, 0, wib).Unix() {
		t.Errorf("%+v", v.Outages)
	}
}

func TestPercentIsNeverRoundedToAWholeStory(t *testing.T) {
	for _, c := range []struct {
		ok, fail int64
		want     float64
	}{{129599, 1, 99.99}, {1, 129599, 0.01}, {10, 0, 100}, {0, 3, 0}, {2, 1, 66.66}} {
		if got := share(store.Checks{OK: c.ok, Fail: c.fail}); got == nil || *got != c.want {
			t.Errorf("%d/%d: %v", c.ok, c.fail, *got)
		}
	}
	if share(store.Checks{}) != nil || meanMS(store.Checks{Fail: 2}) != nil {
		t.Error("no data is no number")
	}
}

func TestBarsFollowTheClockOfThePanel(t *testing.T) {
	ny, err := time.LoadLocation("America/New_York")
	if err != nil {
		t.Fatal(err)
	}
	const h = 3600
	now := time.Date(2026, 11, 3, 9, 30, 0, 0, ny) // summer time ended on 1 November: that day has 25 hours
	s := uptimeStarts(7, now)
	if len(s) != 7 || s[5]-s[4] != 25*h || s[6]-s[5] != 24*h || time.Unix(s[4], 0).In(ny).Format("02 15:04") != "01 00:00" {
		t.Fatalf("%v", s)
	}
	hours := []store.HourChecks{{T: s[4] - h, Checks: store.Checks{Fail: 1}}, {T: s[4], Checks: store.Checks{OK: 1, MS: 10}}, {T: s[4] + 24*h, Checks: store.Checks{OK: 2, MS: 50}}, {T: s[5], Checks: store.Checks{OK: 4, MS: 40}}, {T: s[0] - h, Checks: store.Checks{Fail: 9}}}
	v := uptimeReport(hours, 7, 0, now)
	if v.Bars[3].Fail != 1 || v.Bars[4].OK != 3 || v.Bars[5].OK != 4 || v.Fail != 1 || *v.MS != 14 || v.Bars[6].Pct != nil {
		t.Errorf("%+v", v)
	}
	india := time.FixedZone("IST", 19800) // half an hour next to the hours of the table
	if s := uptimeStarts(1, time.Date(2026, 12, 29, 10, 45, 0, 0, india)); len(s) != 24 || s[23] != time.Date(2026, 12, 29, 10, 30, 0, 0, india).Unix() {
		t.Errorf("%v", s)
	}
	for days, n := range map[int]int{1: 24, 7: 7, 30: 30, 90: 90} {
		if s := uptimeStarts(days, now); len(s) != n || s[n-1] > now.Unix() {
			t.Errorf("%d days: %d bars", days, len(s))
		}
	}
}

func TestAnHourEndsOnTheHour(t *testing.T) {
	w := newWorld(t, "toko")
	w.set(time.Date(2026, 12, 29, 9, 58, 0, 0, wib))
	w.minutes(2)
	w.answer("toko", 500)
	w.minutes(2) // 10:00 and 10:01
	v := w.read("toko", 1)
	if n := len(v.Bars); v.Bars[n-2].OK != 2 || v.Bars[n-2].Fail != 0 || v.Bars[n-1].OK != 0 || v.Bars[n-1].Fail != 2 || v.First != at(9, 0) {
		t.Errorf("%+v", v)
	}
}

func TestHistoryIsWrittenInParts(t *testing.T) {
	w := newWorld(t, "toko")
	stored := func() int {
		n, _ := w.Store.Uptime("toko", 0, at(23, 0))
		if len(n) == 0 {
			return 0
		}
		return int(n[0].OK + n[0].Fail)
	}
	w.minutes(5)
	if stored() != 0 {
		t.Error("written every minute")
	}
	w.minutes(1)
	if stored() != 6 {
		t.Errorf("after five minutes: %d", stored())
	}
	w.minutes(1)
	ctx, stop := context.WithCancel(context.Background())
	stop()
	RunUptime(ctx, w.App, w.docker)
	if stored() != 7 {
		t.Errorf("at the end: %d", stored())
	}
}

func TestRemovedSitesAndOldHoursAreCleanedUp(t *testing.T) {
	w := newWorld(t, "toko", "blog", "lama")
	w.answer("toko", 0)
	w.minutes(3)
	w.read("toko", 1) // writes
	old := w.Now().AddDate(0, 0, -91).Unix()
	if err := w.Store.SaveUptime(map[store.SiteTime]store.Checks{{Site: "blog", T: old}: {OK: 1}}, []store.Outage{{Site: "blog", Start: old, Last: old, Back: old + 60}}); err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(w.SiteFile("toko")); err != nil {
		t.Fatal(err)
	}
	forget(w.App, "toko")
	if got, _ := w.Store.UptimeSites(); len(got) != 2 {
		t.Errorf("removed in the panel: %v", got)
	}
	w.move("sites/lama.conf", "sites/lama.conf.disabled")
	w.clock.Add(int64(7 * time.Hour))
	w.minutes(1)
	if got, _ := w.Store.UptimeSites(); len(got) != 2 {
		t.Errorf("a paused site keeps its history: %v", got)
	}
	if w.Store.UptimeSince("blog") <= old {
		t.Error("kept for longer than 90 days")
	}
	if err := os.Remove(w.SiteFile("lama") + ".disabled"); err != nil {
		t.Fatal(err)
	}
	w.clock.Add(int64(7 * time.Hour))
	w.minutes(1)
	if got, _ := w.Store.UptimeSites(); len(got) != 1 || got[0] != "blog" {
		t.Errorf("removed in the terminal: %v", got)
	}
	if err := os.Remove(w.SiteFile("blog")); err != nil {
		t.Fatal(err)
	}
	w.clock.Add(int64(7 * time.Hour))
	w.minutes(1)
	if got, _ := w.Store.UptimeSites(); len(got) != 1 {
		t.Error("a folder that shows no site at all must not delete everything")
	}
}

func TestAResultIsSharedWithTheWebsitePage(t *testing.T) {
	w := newWorld(t, "toko")
	w.answer("toko", 500)
	if rows := ListSiteRows(w.App); rows[0].HTTP != 500 || !rows[0].Failing(true) {
		t.Fatalf("%+v", rows)
	}
	w.clock.Add(int64(20 * time.Second))
	w.minutes(1)
	if n := w.asked.Load(); n != 1 {
		t.Errorf("checked again after 20 seconds: %d", n)
	}
	w.minutes(1)
	if n := w.asked.Load(); n != 2 {
		t.Errorf("an old result was used again: %d", n)
	}
	if v := w.read("toko", 1); v.Fail != 2 {
		t.Errorf("%+v", v)
	}
}

func TestChecksAreLimited(t *testing.T) {
	names := []string{}
	for i := range 40 {
		names = append(names, fmt.Sprintf("s%d", i))
	}
	w := newWorld(t, names...)
	w.slow = 20 * time.Millisecond
	w.minutes(1)
	if n, m := w.asked.Load(), w.most.Load(); n != 40 || m > uptimeAtOnce {
		t.Errorf("%d checks, %d at the same time", n, m)
	}
	ctx, stop := context.WithCancel(context.Background())
	stop()
	uptimeTick(ctx, w.App, w.docker)
	if n := w.asked.Load(); n != 40 {
		t.Errorf("checks after the end: %d", n)
	}
}

func TestRemovalDuringACheck(t *testing.T) {
	w := newWorld(t, "toko")
	w.slow = 200 * time.Millisecond
	done := make(chan struct{})
	go func() { defer close(done); w.minutes(1) }()
	for w.busy.Load() == 0 {
		time.Sleep(time.Millisecond)
	}
	forgetUptime(w.App, "toko")
	<-done
	if v := w.read("toko", 1); v.OK+v.Fail != 0 {
		t.Errorf("a new site with this name inherits a check of the old one: %+v", v)
	}
}

func TestReadingWhileChecksRun(t *testing.T) {
	w := newWorld(t, "toko", "blog")
	w.answer("blog", 0)
	var wg sync.WaitGroup
	for _, f := range []func(){func() { w.minutes(30) }, func() { ListSiteRows(w.App) }, func() { w.read("blog", 7) }, func() { forgetUptime(w.App, "toko") }} {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for range 5 {
				f()
			}
		}()
	}
	wg.Wait()
	if v := w.read("blog", 7); v.OK != 0 || v.Total != 1 {
		t.Errorf("%+v", v)
	}
}
