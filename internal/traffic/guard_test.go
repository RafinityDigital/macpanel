package traffic_test

import (
	"encoding/json"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/traffic"
)

func secs(n int) time.Duration { return time.Duration(n) * time.Second }

// ask writes one refused request for a secret file into the log.
func (e *guardEnv) ask(site, ip, page string) {
	e.raw(fmt.Sprintf(`{"t":%d.5,"h":"%s.public.invalid","ip":"%s","m":"GET","u":"%s","s":403,"b":1,"d":0.1,"a":"Mozilla/5.0","r":"secret","v":"block","l":"","c":"SG","p":0,"q":0}`+"\n", e.Now().Unix(), site, ip, page))
}

func (e *guardEnv) attack(ip string, n int) {
	for i := range n {
		e.ask("toko", ip, fmt.Sprintf("/.env?%d", i))
	}
}

func (e *guardEnv) round() { traffic.GuardRound(e.App) }

func (e *guardEnv) calls(prefix string) []string {
	b, _ := os.ReadFile(filepath.Join(e.Root, "calls.log"))
	return slices.DeleteFunc(strings.Split(string(b), "\n"), func(l string) bool { return !strings.HasPrefix(l, prefix) || l == "" })
}

func (e *guardEnv) bans() []string {
	e.t.Helper()
	g, err := core.ReadGuard(e.App)
	if err != nil {
		e.t.Fatal(err)
	}
	out := []string{}
	for _, b := range g.Bans {
		out = append(out, b.IP)
	}
	return out
}

type event struct {
	ID, Kind, IP, CC, Why, User, What string
	T, N, Until                       int64
	Sites                             []string
	Signs                             []store.GuardSign
}

func (e *guardEnv) events(days int) ([]event, bool) {
	e.t.Helper()
	code, body := e.get(fmt.Sprintf("/api/waf/events?days=%d", days))
	var d struct {
		Events []event
		More   bool
	}
	if code != 200 || json.Unmarshal([]byte(body), &d) != nil || strings.Contains(body, "null") {
		e.t.Fatalf("%d %s", code, body)
	}
	return d.Events, d.More
}

func (e *guardEnv) kinds() string {
	e.t.Helper()
	list, _ := e.events(7)
	out := []string{}
	for _, x := range list {
		s := x.Kind
		for _, more := range []string{x.IP, x.Why, x.User} {
			if more != "" {
				s += ":" + more
			}
		}
		out = append(out, s)
	}
	return strings.Join(out, " ")
}

type wafPage struct {
	Auto struct {
		On    bool
		Limit int
		Error string
		Home  core.Home
		Bans  []struct {
			IP, CC, Why  string
			At, Until, N int64
			Again        bool
			Sites        []string
		}
	}
	Urgent struct {
		Level string
		At    int64
	}
}

func (e *guardEnv) page() wafPage {
	e.t.Helper()
	var p wafPage
	code, body := e.get("/api/waf?days=1")
	if code != 200 || json.Unmarshal([]byte(body), &p) != nil || strings.Contains(body, `"bans":null`) {
		e.t.Fatalf("%d %s", code, body)
	}
	return p
}

func TestAnAttackerIsBlockedForAnHourAndTheHistoryShowsWhy(t *testing.T) {
	e := newGuard(t)
	e.attack("203.0.113.7", 19)
	e.round()
	if n := e.calls("waf auto"); len(n) != 0 {
		t.Fatalf("19 signs are not enough: %v", n)
	}
	e.ask("blog", "203.0.113.7", "/.env?token=RAHASIA123")
	e.attack("203.0.113.8", 25)
	e.round()
	if n := e.calls("waf auto ban"); len(n) != 1 || !strings.Contains(n[0], `"minutes":60,"again":false,"why":"secret","sites":["blog","toko"]`) {
		t.Fatalf("both in one command: %v", n)
	}
	p, now := e.page(), e.Now().Unix()
	if len(p.Auto.Bans) != 2 || !p.Auto.On || p.Auto.Limit != 20 || p.Auto.Error != "" {
		t.Fatalf("%+v", p)
	}
	b := p.Auto.Bans[slices.IndexFunc(e.bans(), func(ip string) bool { return ip == "203.0.113.7" })]
	if b.CC != "SG" || b.Why != "secret" || b.N != 20 || b.Until != now+3600 || b.Again {
		t.Errorf("%+v", b)
	}
	list, more := e.events(1)
	if len(list) != 2 || more {
		t.Fatalf("%+v", list)
	}
	x := list[slices.IndexFunc(list, func(x event) bool { return x.IP == "203.0.113.7" })]
	if x.Kind != "block" || x.CC != "SG" || x.N != 20 || x.Until != now+3600 || len(x.Signs) != 20 || x.Signs[0].Path != "/.env?0" || x.Signs[0].Status != 403 || x.Signs[0].Site != "toko" {
		t.Errorf("%+v", x)
	}
	if last := x.Signs[19]; last.Site != "blog" || strings.Contains(last.Path, "RAHASIA123") {
		t.Errorf("a secret in the address is masked like in the log: %+v", last)
	}
	e.round()
	if n := e.calls("waf auto"); len(n) != 1 {
		t.Errorf("a block that is there is not asked for again: %v", n)
	}
	// What nginx refuses from now on is a refusal and not a visit.
	e.raw(fmt.Sprintf(`{"t":%d.5,"h":"toko.public.invalid","ip":"203.0.113.7","m":"GET","u":"/","s":403,"b":1,"d":0.1,"a":"","r":"","v":"auto","l":"","p":0,"q":0}`+"\n", now))
	e.round()
	var s struct{ Requests, Blocked int64 }
	if _, body := e.get("/api/sites/toko/traffic?days=1"); json.Unmarshal([]byte(body), &s) != nil || s.Requests != 0 || s.Blocked != 45 {
		t.Errorf("%+v", s)
	}
}

func TestABlockRunsOutAndTheNextOneIsLonger(t *testing.T) {
	e := newGuard(t)
	e.attack("2001:db8:1:2::5", 10)
	e.attack("2001:db8:1:2:ffff::9", 10) // the same pages: one visitor with many addresses
	e.round()
	if n := e.calls("waf auto"); len(n) != 0 {
		t.Fatalf("the same page from the same network counts once: %v", n)
	}
	e.ask("toko", "2001:db8:1:2:aaaa::1", "/.git/config")
	for i := range 9 {
		e.ask("toko", fmt.Sprintf("2001:db8:1:2::%d", i), fmt.Sprintf("/x%d/.env", i))
	}
	e.round()
	if got := e.bans(); fmt.Sprint(got) != "[2001:db8:1:2::/64]" {
		t.Fatal(got)
	}
	e.move(3601)
	e.round()
	if n := e.calls("waf auto tidy"); len(n) != 1 || len(e.bans()) != 0 {
		t.Fatalf("%v %v", n, e.bans())
	}
	e.round()
	if n := e.calls("waf auto tidy"); len(n) != 1 {
		t.Errorf("nothing left to tidy: %v", n)
	}
	e.attack("2001:db8:1:2::77", 20)
	e.round()
	if n := e.calls("waf auto ban"); len(n) != 2 || !strings.Contains(n[1], `"minutes":1440,"again":true`) {
		t.Fatalf("%v", n)
	}
	if got := e.kinds(); got != "again:2001:db8:1:2::/64:secret expire:2001:db8:1:2::/64 block:2001:db8:1:2::/64:secret" {
		t.Error(got)
	}
	e.move(8 * 24 * 3600)
	e.round()
	e.attack("2001:db8:1:2::77", 20)
	e.round()
	if n := e.calls("waf auto ban"); len(n) != 3 || !strings.Contains(n[2], `"again":false`) {
		t.Errorf("after more than seven days it is a first time again: %v", n)
	}
}

func TestWhoeverTheOwnerLetsGoStartsFromZero(t *testing.T) {
	e := newGuard(t)
	e.attack("203.0.113.7", 20)
	e.round()
	for i := range 5 { // what nginx still let through while it was reloading
		e.ask("toko", "203.0.113.7", fmt.Sprintf("/sisa%d/.env", i))
	}
	e.round()
	if code, body := e.post("/api/waf/auto/release", `{"ip":"203.0.113.7"}`); code != 200 || len(e.bans()) != 0 {
		t.Fatalf("%d %s", code, body)
	}
	e.move(10)
	e.attack("203.0.113.7", 19)
	e.round()
	if n := e.calls("waf auto ban"); len(n) != 1 {
		t.Fatalf("counted from zero: %v", n)
	}
	e.ask("toko", "203.0.113.7", "/.env.bak")
	e.round()
	if n := e.calls("waf auto ban"); len(n) != 2 || !strings.Contains(n[1], `"minutes":60,"again":false`) {
		t.Fatalf("a mistake of the panel does not make the next block longer: %v", n)
	}
	// The same from the terminal, where the panel only sees that the block is gone.
	e.put("nginx/guard/guard.json", `{"auto":{"on":true,"limit":20,"bans":[]}}`)
	e.move(10)
	e.round()
	e.attack("203.0.113.7", 20)
	e.round()
	if n := e.calls("waf auto ban"); len(n) != 3 || !strings.Contains(n[2], `"again":false`) {
		t.Fatalf("%v", n)
	}
	e.move(10)
	for _, then := range []string{"allow", "block"} {
		ip := map[string]string{"allow": "203.0.113.7", "block": "198.51.100.9"}[then]
		if then == "block" {
			e.attack(ip, 20)
			e.round()
		}
		if code, body := e.post("/api/waf/auto/release", fmt.Sprintf(`{"ip":%q,"then":%q}`, ip, then)); code != 200 {
			t.Fatalf("%d %s", code, body)
		}
		if n := e.calls("waf ip " + then); len(n) != 1 || !strings.Contains(n[0], ip) || slices.Contains(e.bans(), ip) {
			t.Errorf("%s: %v %v", then, n, e.bans())
		}
		e.move(10)
	}
	want := "release:198.51.100.9:block:admin block:198.51.100.9:secret release:203.0.113.7:allow:admin block:203.0.113.7:secret release:203.0.113.7 block:203.0.113.7:secret release:203.0.113.7:admin block:203.0.113.7:secret"
	if got := e.kinds(); got != want {
		t.Errorf("\n got %s\nwant %s", got, want)
	}
	// Whoever the owner allows or blocks is not sent again and again.
	before := len(e.calls("waf auto ban"))
	for range 5 {
		e.attack("203.0.113.7", 30)
		e.round()
		e.move(10)
	}
	if n := len(e.calls("waf auto ban")) - before; n != 1 {
		t.Errorf("%d commands for an allowed address", n)
	}
}

func TestReleaseRefusesWhatMakesNoSense(t *testing.T) {
	e := newGuard(t)
	for body, want := range map[string]string{
		`{"ip":"203.0.113.0/24"}`: "err.traffic.ip_invalid", `{"ip":"demo"}`: "err.traffic.ip_invalid", `{"ip":"2001:db8::/32"}`: "err.traffic.ip_invalid",
		`{"ip":"203.0.113.7","then":"x"}`: "err.traffic.auto_then", `{"ip":"100.64.0.20","then":"block"}`: "err.traffic.auto_own",
	} {
		if code, got := e.post("/api/waf/auto/release", body); code != 400 || !strings.Contains(got, want) {
			t.Errorf("%s: %d %s", body, code, got)
		}
	}
	for body, want := range map[string]string{`{}`: "tidak ada yang diubah", `{"limit":7}`: "err.traffic.auto_limit"} {
		if code, got := e.post("/api/waf/auto", body); code != 400 || !strings.Contains(got, want) {
			t.Errorf("%s: %d %s", body, code, got)
		}
	}
	if n := e.calls("waf"); len(n) != 0 {
		t.Errorf("%v", n)
	}
	if code, got := e.post("/api/waf/auto/release", `{"ip":"203.0.113.7"}`); code != 422 || !strings.Contains(got, "tidak sedang terblokir") {
		t.Errorf("%d %s", code, got)
	}
}

func TestTheSwitchOpensEverythingAndTheLimitIsUsed(t *testing.T) {
	e := newGuard(t)
	e.attack("203.0.113.7", 20)
	e.round()
	e.move(10)
	if code, body := e.post("/api/waf/auto", `{"on":false}`); code != 200 {
		t.Fatalf("%d %s", code, body)
	}
	e.attack("203.0.113.8", 40)
	e.round()
	if n := e.calls("waf auto ban"); len(n) != 1 || len(e.bans()) != 0 || e.page().Auto.On {
		t.Fatalf("%v", n)
	}
	e.move(10)
	if code, _ := e.post("/api/waf/auto", `{"on":true,"limit":10}`); code != 200 {
		t.Fatal(code)
	}
	e.round()
	e.move(10)
	e.attack("203.0.113.9", 10)
	e.round()
	if got := e.bans(); fmt.Sprint(got) != "[203.0.113.9]" || e.page().Auto.Limit != 10 {
		t.Fatalf("only what came after it was turned on, at the new limit: %v", got)
	}
	e.move(10)
	e.put("nginx/guard/guard.json", `{"auto":{"on":true,"limit":50,"bans":[]}}`) // in the terminal
	e.round()
	if got := e.kinds(); got != "release:203.0.113.9 limit block:203.0.113.9:secret auto_on:admin auto_off:admin block:203.0.113.7:secret" && got != "limit release:203.0.113.9 block:203.0.113.9:secret auto_on:admin auto_off:admin block:203.0.113.7:secret" {
		t.Error(got)
	}
}

// A refusal of nginx must neither lose anybody nor cause a command every ten seconds.
func TestABlockThatCannotBeMadeWaitsAndIsReported(t *testing.T) {
	e := newGuard(t)
	e.put("fail", "nginx menolak konfigurasinya")
	e.attack("203.0.113.8", 20)
	e.round()
	if since, _ := traffic.GuardStuck(e.App); since.IsZero() {
		t.Fatal("somebody waits")
	}
	if got := e.page().Auto.Error; got != "" {
		t.Errorf("ten seconds are not worth a word: %q", got)
	}
	for range 180 { // half an hour
		e.round()
		e.move(10)
	}
	if n := len(e.calls("waf auto ban")) - 1; n < 5 || n > 12 {
		t.Errorf("%d tries in half an hour", n)
	}
	if got := e.page().Auto.Error; got != "nginx menolak konfigurasinya" {
		t.Errorf("%q", got)
	}
	if rows := e.Store.RecentAudit(50); slices.ContainsFunc(rows, func(r store.AuditRow) bool { return strings.HasPrefix(r.Action, "waf") }) {
		t.Errorf("not in the audit log: %+v", rows)
	}
	e.put("fail", "")
	e.move(300)
	e.round()
	if got := e.bans(); !slices.Contains(got, "203.0.113.8") || e.page().Auto.Error != "" {
		t.Errorf("%v", got)
	}
}

func TestTheHistoryKnowsABlockWhoseAnswerWasLost(t *testing.T) {
	e := newGuard(t)
	e.put("mute", "1")
	e.attack("203.0.113.7", 20)
	e.round()
	e.put("mute", "")
	e.move(10)
	e.round()
	e.round()
	if got := e.kinds(); got != "block:203.0.113.7:secret" || len(e.calls("waf auto ban")) != 1 {
		t.Errorf("%s %v", got, e.calls("waf auto ban"))
	}
	if since, _ := traffic.GuardStuck(e.App); !since.IsZero() {
		t.Error("nothing waits anymore")
	}
}

func TestADamagedFileOrAFullListIsSaid(t *testing.T) {
	e := newGuard(t)
	e.put("full", "1")
	e.attack("203.0.113.7", 20)
	e.round()
	e.move(70)
	if got := e.page().Auto.Error; core.ErrBody(got)["code"] != "err.traffic.auto_full" {
		t.Errorf("%q", got)
	}
	e.put("nginx/guard/guard.json", `{"auto":`)
	e.round()
	if p := e.page(); core.ErrBody(p.Auto.Error)["code"] != "err.traffic.auto_damaged" {
		t.Errorf("%+v", p)
	}
	if since, _ := traffic.GuardStuck(e.App); since.IsZero() {
		t.Error("the address still waits")
	}
	if err := os.Remove(filepath.Join(e.NginxDir, "guard/guard.json")); err != nil {
		t.Fatal(err)
	}
	if p := e.page(); p.Auto.Error != "" || !p.Auto.On || p.Auto.Limit != 20 {
		t.Errorf("never set up is not damaged: %+v", p)
	}
}

func TestDeletingTheDataAlsoDeletesTheHistory(t *testing.T) {
	e := newGuard(t)
	attackBoth := func() {
		e.attack("203.0.113.7", 20)
		for i := range 10 {
			e.ask("blog", "203.0.113.8", fmt.Sprintf("/.env?%d", i))
			e.ask("toko", "203.0.113.8", fmt.Sprintf("/.env?%d", i))
		}
		e.round()
	}
	attackBoth()
	if code, body := e.post("/api/waf/ip", `{"action":"block","ip":"198.51.100.1"}`); code != 200 {
		t.Fatalf("%d %s", code, body)
	}
	if err := e.Store.RemoveTraffic("toko", e.Now().Unix()); err != nil {
		t.Fatal(err)
	}
	list, _ := e.events(7)
	if len(list) != 2 {
		t.Fatalf("%+v", list)
	}
	x := list[slices.IndexFunc(list, func(x event) bool { return x.Kind == "block" })]
	if x.IP != "203.0.113.8" || fmt.Sprint(x.Sites) != "[blog]" || len(x.Signs) != 10 || slices.ContainsFunc(x.Signs, func(s store.GuardSign) bool { return s.Site != "blog" }) {
		t.Errorf("only what it did at the other site is left: %+v", x)
	}
	e.move(10)
	e.attack("203.0.113.9", 15)
	e.round()
	if code, body := e.post("/api/traffic/clear", `{"all":true}`); code != 200 {
		t.Fatalf("%d %s", code, body)
	}
	if got := e.kinds(); got != "" {
		t.Errorf("addresses in the audit log are not shown either: %s", got)
	}
	if p := e.page(); len(p.Auto.Bans) != 2 || p.Auto.Bans[0].CC != "" || p.Auto.Bans[0].N != 0 {
		t.Errorf("who is blocked stays blocked: %+v", p.Auto.Bans)
	}
	for i := range 10 {
		e.ask("toko", "203.0.113.9", fmt.Sprintf("/lagi%d/.env", i))
	}
	e.round()
	if got := e.bans(); slices.Contains(got, "203.0.113.9") {
		t.Error("the counter was emptied as well")
	}
}

func TestTheHistoryIsKeptAsLongAsTheVisits(t *testing.T) {
	e := newGuard(t)
	now := e.Now().Unix()
	const day = 24 * 3600
	for _, d := range []int64{2, 6, 20, 40} {
		if err := e.Store.AddGuard(store.GuardEvent{T: now - d*day, Kind: "block", IP: fmt.Sprintf("203.0.113.%d", d), Until: now - d*day + 3600, Sites: []string{"toko"}}); err != nil {
			t.Fatal(err)
		}
	}
	left := func() string {
		rows, err := e.Store.GuardEvents(0, now, 100)
		if err != nil {
			t.Fatal(err)
		}
		out := []string{}
		for _, r := range rows {
			out = append(out, r.IP)
		}
		return strings.Join(out, " ")
	}
	traffic.Tidy(e.App)
	if got := left(); got != "203.0.113.2 203.0.113.6 203.0.113.20" {
		t.Error(got)
	}
	if code, body := e.post("/api/traffic/storage", `{"keep":7,"raw":7}`); code != 200 {
		t.Fatalf("%d %s", code, body)
	}
	if got := left(); got != "203.0.113.2 203.0.113.6" {
		t.Errorf("a shorter time deletes at once: %s", got)
	}
	many := []store.GuardEvent{}
	for i := range 3100 {
		many = append(many, store.GuardEvent{T: now, Kind: "block", IP: fmt.Sprintf("198.51.%d.%d", i/250, i%250), Until: now + 60})
	}
	if err := e.Store.AddGuard(many...); err != nil {
		t.Fatal(err)
	}
	if rows, _ := e.Store.GuardEvents(0, now, 9999); len(rows) != 3000 || rows[len(rows)-1].IP != "198.51.0.100" {
		t.Errorf("%d rows, the oldest %s", len(rows), rows[len(rows)-1].IP)
	}
	if list, more := e.events(1); len(list) != 200 || !more {
		t.Errorf("%d %v", len(list), more)
	}
}

func TestTheHistoryAlsoHasWhatTheOwnerDid(t *testing.T) {
	e := newGuard(t)
	at := e.Now()
	for i, x := range [][2]string{
		{"public_on", "toko ttl=120m -> ok"}, {"public_on", "blog ttl=0 -> ok"}, {"public_on", "blog ttl=0 -> gagal"}, {"public_fixed", "toko host=www -> ok"},
		{"public_off", "toko -> ok"}, {"waf_ip", "block 198.51.100.1 -> ok"}, {"waf_rule", "add AhrefsBot -> ok"}, {"waf_site", "toko -> ok"}, {"site_add", "toko -> ok"},
	} {
		e.Store.Audit("budi", x[0], x[1], "100.64.0.1", at.Add(secs(i-20)))
	}
	list, _ := e.events(1)
	got := ""
	for _, x := range list {
		got += fmt.Sprintln(x.Kind, x.Why, x.Sites, x.IP, x.What, x.User, max(0, x.Until-x.T))
	}
	want := "list add []  AhrefsBot budi 0\nlist block [] 198.51.100.1  budi 0\nclose  [toko]   budi 0\nopen fixed [toko]   budi 0\nopen temp [blog]   budi 0\nopen temp [toko]   budi 7200\n"
	if got != want {
		t.Errorf("\n got %s\nwant %s", got, want)
	}
	if _, body := e.get("/api/waf/events?days=1"); strings.Contains(body, "100.64.0.1") {
		t.Error("the address of the owner is not part of it")
	}
	if code, _ := e.get("/api/waf/events?days=2"); code != 400 {
		t.Error(code)
	}
}

// An update, a deploy or a restore can hold the lock of the panel for hours.
func TestBlockingAndUnblockingDoNotWaitBehindALongJob(t *testing.T) {
	old := core.UrgentWait
	core.UrgentWait = 50 * time.Millisecond
	t.Cleanup(func() { core.UrgentWait = old })
	e := newGuard(t)
	e.attack("203.0.113.7", 20)
	e.Mu.Lock()
	e.round()
	if got := e.bans(); fmt.Sprint(got) != "[203.0.113.7]" {
		t.Fatalf("blocked while the other job runs: %v", got)
	}
	if code, body := e.post("/api/waf/auto/release", `{"ip":"203.0.113.7","then":""}`); code != 200 || len(e.bans()) != 0 {
		t.Fatalf("opened again while the other job runs: %d %s %v", code, body, e.bans())
	}
	if e.Mu.TryLock() {
		t.Fatal("the lock of the other job must stay as it is")
	}
	e.Mu.Unlock()
}

func TestTheEmergencyModeDoesNotWaitBehindALongJob(t *testing.T) {
	old := core.UrgentWait
	core.UrgentWait = 100 * time.Millisecond
	t.Cleanup(func() { core.UrgentWait = old })
	e := newGuard(t)
	e.round() // the state before
	if code, _ := e.post("/api/public/emergency", `{"level":"x"}`); code != 400 {
		t.Error(code)
	}
	e.Mu.Lock()
	for _, level := range []string{"maint", "cut"} {
		if code, body := e.post("/api/public/emergency", `{"level":"`+level+`"}`); code != 202 || !strings.Contains(body, `"antre"`) {
			t.Fatalf("%d %s", code, body)
		}
		done := make(chan struct{})
		go func() { e.BG.Wait(); close(done) }()
		select {
		case <-done:
		case <-time.After(30 * time.Second):
			t.Fatalf("%s waits for the other job", level)
		}
		if n := e.calls("public emergency " + level); len(n) != 1 {
			t.Fatalf("%s was not run: %v", level, n)
		}
		if e.Mu.TryLock() {
			t.Fatal("the lock of the other job must stay as it is")
		}
	}
	if code, _ := e.post("/api/public/emergency", `{"level":"off"}`); code != 202 {
		t.Fatal(code)
	}
	time.Sleep(300 * time.Millisecond)
	if n := e.calls("public emergency off"); len(n) != 0 {
		t.Error("opening again waits for its turn")
	}
	e.Mu.Unlock()
	e.BG.Wait()
	if got := e.kinds(); len(e.calls("public emergency off")) != 1 || got != "normal:admin cut:admin maint:admin" {
		t.Errorf("%q", got)
	}
}

const attacker, homeIP = "198.51.100.4", "203.0.113.7"

// open plays `macpanel public on` for a site; until: seconds from now, 0 = no time limit.
func (e *guardEnv) open(site string, until int64, more string) {
	e.t.Helper()
	dir := filepath.Join(e.Home, ".config/macminiops/public")
	if err := os.MkdirAll(dir, 0o700); err != nil {
		e.t.Fatal(err)
	}
	if until != 0 {
		until += e.Now().Unix()
	}
	if err := os.WriteFile(filepath.Join(dir, site+".json"), fmt.Appendf(nil, `{"port":8450,"url":"","expires":%d%s}`, until, more), 0o600); err != nil {
		e.t.Fatal(err)
	}
}

func (e *guardEnv) looks() int { return len(e.calls("waf auto look")) }

func TestTheAddressOfTheHomeIsAskedForOnlyWhileASiteIsOpen(t *testing.T) {
	e := newGuard(t)
	e.put("home", homeIP)
	rounds := func(n int) {
		for range n {
			e.round()
			e.move(10)
		}
	}
	rounds(5)
	if h := e.page().Auto.Home; e.looks() != 0 || h != (core.Home{On: true, Why: "never"}) {
		t.Fatalf("no site is open: %d %+v", e.looks(), h)
	}
	e.open("toko", 0, `,"kind":"fixed","paused":true`)
	e.open("blog", -5, "")
	rounds(2)
	if e.looks() != 0 {
		t.Fatal("a paused site and one whose time is up are not open")
	}
	e.open("demo", 7200, "")
	at := e.Now().Unix()
	e.round()
	if h := e.page().Auto.Home; e.looks() != 1 || h != (core.Home{On: true, IP: homeIP, At: at}) {
		t.Fatalf("at once when the first one opens: %d %+v", e.looks(), h)
	}
	rounds(89)
	if e.looks() != 1 {
		t.Fatalf("%d questions within 15 minutes", e.looks())
	}
	rounds(92)
	if e.looks() != 3 {
		t.Errorf("%d questions in half an hour, want one every 15 minutes", e.looks())
	}
	for _, level := range []string{"cut", "maint"} {
		before := e.looks()
		b := fmt.Sprintf(`{"auto":{"on":true,"limit":20,"bans":[]},"urgent":{"level":%q,"at":1}}`, level)
		e.put("nginx/guard/guard.json", b)
		e.move(1000)
		e.round()
		if got := e.looks() - before; got != map[string]int{"cut": 0, "maint": 1}[level] {
			t.Errorf("%s: %d questions", level, got)
		}
	}
	for _, off := range []string{`{"on":false,"limit":20}`, `{"on":true,"home":{"on":false}}`, `5`} {
		before := e.looks()
		e.put("nginx/guard/guard.json", `{"auto":`+off+`}`)
		e.move(1000)
		e.round()
		if want := map[bool]int{true: 1}[off == "5"]; e.looks()-before != want { // the CLI itself refuses to ask then
			t.Errorf("%s: %d questions", off, e.looks()-before)
		}
	}
	if rows := e.Store.RecentAudit(50); slices.ContainsFunc(rows, func(r store.AuditRow) bool { return strings.HasPrefix(r.Action, "waf") }) {
		t.Errorf("a question is not in the audit log: %+v", rows)
	}
	if got := e.kinds(); got != "auto_on normal auto_off maint cut" { // what this test did to the file
		t.Errorf("nor in the history: %s", got)
	}
}

func TestAQuestionThatFailsIsNotRepeatedAndDoesNotFillTheLog(t *testing.T) {
	e := newGuard(t)
	e.open("toko", 0, "")
	e.put("fail", "disk penuh")
	var out strings.Builder
	log.SetOutput(&out)
	t.Cleanup(func() { log.SetOutput(os.Stderr) })
	for range 6 * 60 { // an hour
		e.round()
		e.move(10)
	}
	if n := e.looks(); n != 4 {
		t.Errorf("%d questions in an hour", n)
	}
	if n := strings.Count(out.String(), "alamat internet rumah"); n != 1 || !strings.Contains(out.String(), "disk penuh") {
		t.Errorf("%d lines in the log: %s", n, out.String())
	}
	e.put("fail", "")
	for _, why := range []string{"vpn", "offline"} {
		e.put("home", why)
		e.move(1000)
		e.round()
		if h := e.page().Auto.Home; !h.On || h.IP != "" || h.Why != why {
			t.Errorf("%+v", h)
		}
	}
	if strings.Count(out.String(), "\n") != 1 {
		t.Errorf("not knowing the address is no failure: %s", out.String())
	}
}

func TestThePanelThatStartsAgainDoesNotAskAgain(t *testing.T) {
	e := newGuard(t)
	e.open("toko", 0, "")
	e.put("home", homeIP)
	e.put("nginx/guard/guard.json", fmt.Sprintf(`{"auto":{"on":true,"limit":20,"home":{"on":true,"ip":%q,"at":%d}}}`, homeIP, e.Now().Unix()-600))
	e.round()
	e.move(290)
	e.round()
	if e.looks() != 0 {
		t.Fatal("somebody asked ten minutes ago")
	}
	e.move(20)
	e.round()
	if e.looks() != 1 {
		t.Error("fifteen minutes are over")
	}
}

func TestNobodyAtHomeIsBlocked(t *testing.T) {
	e := newGuard(t)
	e.open("toko", 0, "")
	e.put("home", "offline")
	e.attack(homeIP, 20)
	e.round()
	if got := e.bans(); fmt.Sprint(got) != "["+homeIP+"]" {
		t.Fatalf("nobody knows who that is yet: %v", got)
	}
	e.put("home", homeIP)
	e.move(1000)
	e.round()
	e.move(10)
	e.round()
	if got := e.kinds(); len(e.bans()) != 0 || got != "release:"+homeIP+":home block:"+homeIP+":secret" {
		t.Fatalf("%v %s", e.bans(), got)
	}
	before := len(e.calls("waf auto ban"))
	for range 5 {
		e.attack(homeIP, 30)
		e.attack(attacker, 5)
		e.round()
		e.move(10)
	}
	if n := len(e.calls("waf auto ban")) - before; n != 1 || len(e.bans()) != 0 {
		t.Errorf("%d commands for somebody at home, blocked: %v", n, e.bans())
	}
	if since, _ := traffic.GuardStuck(e.App); !since.IsZero() {
		t.Error("nobody waits")
	}
}

func TestWhoTheOwnerLetsGoIsStillHisDoing(t *testing.T) {
	e := newGuard(t)
	now := e.Now().Unix()
	e.attack(homeIP, 20)
	e.round()
	e.put("nginx/guard/guard.json", fmt.Sprintf(`{"auto":{"on":true,"limit":20,"home":{"on":true,"ip":%q,"at":%d},"bans":[{"ip":%q,"at":%d,"until":%d}]}}`, homeIP, now, homeIP, now, now+3600))
	if code, body := e.post("/api/waf/auto/release", `{"ip":"`+homeIP+`"}`); code != 200 {
		t.Fatalf("%d %s", code, body)
	}
	if got := e.kinds(); got != "release:"+homeIP+":admin block:"+homeIP+":secret" {
		t.Error(got)
	}
}

func TestTheSwitchForTheHome(t *testing.T) {
	e := newGuard(t)
	e.open("toko", 0, "")
	e.put("home", homeIP)
	e.round()
	if code, body := e.post("/api/waf/auto", `{"home":false}`); code != 200 {
		t.Fatalf("%d %s", code, body)
	}
	if h := e.page().Auto.Home; h != (core.Home{}) || !e.page().Auto.On {
		t.Fatalf("%+v", h)
	}
	e.move(1000)
	e.round()
	if e.looks() != 1 {
		t.Fatal("nobody may be asked while it is off")
	}
	e.Mu.Lock() // a long job
	old := core.UrgentWait
	core.UrgentWait = 50 * time.Millisecond
	code, body := e.post("/api/waf/auto", `{"home":true}`)
	core.UrgentWait = old
	e.Mu.Unlock()
	if h := e.page().Auto.Home; code != 200 || h.IP != homeIP || e.looks() != 2 {
		t.Fatalf("the owner sees the address at once: %d %s %+v", code, body, h)
	}
	got := []string{}
	for _, r := range e.Store.RecentAudit(50) {
		if strings.HasPrefix(r.Action, "waf") {
			got = append(got, r.Action+" "+r.Detail)
		}
	}
	if fmt.Sprint(got) != "[waf_auto home_on -> ok waf_auto home_off -> ok]" {
		t.Errorf("%v", got)
	}
	if n := e.calls("waf auto set"); len(n) != 2 || !strings.HasPrefix(n[0], "waf auto set --home off") || !strings.HasPrefix(n[1], "waf auto set --home on") {
		t.Errorf("%v", n)
	}
	if code, _ := e.post("/api/waf/auto", `{"home":"x"}`); code != 400 {
		t.Error(code)
	}
}

// The panel reads the file itself, so it has to see an old or a wrong address the way the CLI does.
func TestWhatIsKnownAboutTheHome(t *testing.T) {
	e := newGuard(t)
	now := e.Now().Unix()
	never := core.Home{On: true, Why: "never"}
	for in, want := range map[string]core.Home{
		`{"on":true,"ip":"203.0.113.7","at":-3500,"why":""}`: {On: true, IP: homeIP, At: now - 3500},
		`{"ip":"203.0.113.7","at":-5}`:                       {On: true, IP: homeIP, At: now - 5},
		`{"on":true,"ip":"203.0.113.7","at":-3600,"why":""}`: never,
		`{"on":true,"ip":"203.0.113.7","at":3600,"why":""}`:  never,
		`{"on":true,"ip":"","at":-5,"why":"vpn"}`:            {On: true, At: now - 5, Why: "vpn"},
		`{"on":true,"ip":"","at":-5,"why":"offline"}`:        {On: true, At: now - 5, Why: "offline"},
		`{"on":true,"ip":"","at":-3700,"why":"vpn"}`:         never,
		`{"on":true,"ip":"","at":-5,"why":"aneh"}`:           never,
		`{"on":false,"ip":"203.0.113.7","at":-5}`:            {},
		`{"on":true,"ip":"10.0.0.1","at":-5}`:                never,
		`{"on":true,"ip":"203.0.113.0/24","at":-5}`:          never,
		`{"on":true,"ip":"2001:db8::1","at":-5}`:             never,
		`{"on":true,"ip":"<b>203.0.113.7</b>","at":-5}`:      never,
		`{"on":true,"ip":5,"at":-5}`:                         never,
		`{}`:                                                 never,
		`"x"`:                                                never,
	} {
		text := regexp.MustCompile(`"at":(-?\d+)`).ReplaceAllStringFunc(in, func(m string) string {
			n, _ := strconv.ParseInt(strings.TrimPrefix(m, `"at":`), 10, 64)
			return fmt.Sprintf(`"at":%d`, now+n)
		})
		e.put("nginx/guard/guard.json", `{"auto":{"on":true,"limit":50,"home":`+text+`}}`)
		if p := e.page(); p.Auto.Home != want || p.Auto.Limit != 50 {
			t.Errorf("%s: %+v", in, p.Auto)
		}
	}
	e.put("nginx/guard/guard.json", `{"auto":{}}`) // of an older version
	if _, body := e.get("/api/waf?days=1"); !strings.Contains(body, `"home":{"on":true,"ip":"","at":0,"why":"never"}`) {
		t.Error(body)
	}
}
