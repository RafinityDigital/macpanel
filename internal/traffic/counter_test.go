package traffic

import (
	"fmt"
	"math/rand/v2"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

func TestWhatIsASignOfAnAttack(t *testing.T) {
	for _, c := range []struct {
		l    line
		want string
	}{
		{line{U: "/.env", S: 403, R: "secret", V: "block"}, "secret"},
		{line{U: "/?id=1'", S: 200, R: "sqli", V: "log"}, "sqli"},
		{line{U: "/?id=1'", S: 429, R: "sqli", V: "log", L: "REJECTED"}, "sqli"},
		{line{U: "/?id=1'", S: 200, R: "sqli"}, ""}, // the rules are off at this site
		{line{U: "/admin", S: 403, V: "path"}, "path"},
		{line{U: "/login", S: 302, Q: 1}, "login"},
		{line{U: "/login", S: 429, Q: 1, L: "REJECTED"}, "login"},
		{line{U: "/login", S: 200, Q: 1, R: "scanner", V: "log"}, "login"}, // each time, not once for the page
		{line{U: "/login", S: 200}, ""},
		{line{U: "/", S: 429, L: "REJECTED"}, ""},
		{line{U: "/", S: 403, V: "country"}, ""}, {line{U: "/", S: 403, V: "ua"}, ""}, {line{U: "/", S: 403, V: "ip"}, ""},
		{line{U: "/", S: 403, V: "auto"}, ""}, {line{U: "/.env", S: 403, R: "secret", V: "auto"}, ""}, {line{U: "/x", S: 404, V: "auto"}, ""},
		{line{U: "/", S: 403, V: "list"}, ""}, {line{U: "/.env", S: 403, R: "secret", V: "list"}, ""}, {line{U: "/login", S: 403, Q: 1, V: "list"}, ""},
		{line{U: "/", S: 503, V: "check"}, ""}, {line{U: "/.env", S: 503, R: "secret", V: "check"}, ""}, {line{U: "/login", S: 503, Q: 1, V: "check"}, ""}, {line{U: "/x", S: 404, V: "check"}, ""},
		{line{U: "/x", S: 403, R: "baru", V: "block"}, ""},
		{line{U: "/login", S: 403, Q: 1, V: "country"}, ""}, {line{U: "/login", S: 403, Q: 1, V: "auto"}, ""}, {line{U: "/login", S: 403, Q: 1, V: "block"}, ""},
		{line{U: "/wp-admin/setup.php?x=/a.png", S: 404}, "missing"}, {line{U: "/backup.zip", S: 404}, "missing"}, {line{U: "/x/robots.txt", S: 404}, "missing"},
		{line{U: "/x", S: 500}, ""}, {line{U: "/x", S: 403}, ""},
		{line{U: "/img/a.PNG?v=2", S: 404}, ""}, {line{U: "/app.js", S: 404}, ""}, {line{U: "/a.css", S: 404}, ""}, {line{U: "/a.js.map", S: 404}, ""},
		{line{U: "/f.woff2", S: 404}, ""}, {line{U: "/v.mp4", S: 404}, ""}, {line{U: "/favicon.ico", S: 404}, ""}, {line{U: "/robots.txt", S: 404}, ""},
		{line{U: "/ads.txt", S: 404}, ""}, {line{U: "/sitemap-1.xml", S: 404}, ""}, {line{U: "/apple-touch-icon-120x120-precomposed.png", S: 404}, ""},
		{line{U: "/manifest.json", S: 404}, ""}, {line{U: "/browserconfig.xml", S: 404}, ""}, {line{U: "/.well-known/assetlinks.json", S: 404}, ""},
		{line{U: "/lama", S: 404, A: "Mozilla/5.0 (compatible; Googlebot/2.1)"}, ""}, {line{U: "/lama", S: 404, A: "Mozilla/5.0 (compatible; bingbot/2.0)"}, ""},
		{line{U: "/.env", S: 403, R: "secret", V: "block", A: "Googlebot/2.1"}, "secret"}, // anybody can use that name
	} {
		if got := signOf(&c.l); got != c.want {
			t.Errorf("%+v: %q, want %q", c.l, got, c.want)
		}
	}
}

const testNow = 1_800_000_000

func (c *counter) test(host, ip, page string, at int64) {
	l := line{T: float64(at), Host: host, IP: ip, U: page, S: 403, R: "secret", V: "block"}
	site, _, _ := strings.Cut(host, ".")
	c.see(&l, site, testNow)
}

func over(c *counter) string {
	out := []string{}
	for _, s := range c.waiting() {
		out = append(out, s.key)
	}
	return strings.Join(out, " ")
}

func TestOnlyStrangersAtAPublicAddressAreCounted(t *testing.T) {
	for _, x := range []struct{ host, ip, want string }{
		{"toko.public.invalid", "203.0.113.7", "203.0.113.7"},
		{"toko.public.invalid", "::ffff:203.0.113.7", "203.0.113.7"},
		{"toko.public.invalid", "2001:db8:1:2:3::4", "2001:db8:1:2::/64"},
		{"toko.lab", "203.0.113.7", ""}, {"toko.public.invalid.lab", "203.0.113.7", ""},
		{"toko.public.invalid", "127.0.0.1", ""}, {"toko.public.invalid", "::1", ""}, // this Mac
		{"toko.public.invalid", "100.64.0.1", ""}, {"toko.public.invalid", "100.127.255.254", ""}, {"toko.public.invalid", "fd7a:115c:a1e0::1", ""}, // Tailscale
		{"toko.public.invalid", "::ffff:100.64.0.1", ""},
		{"toko.public.invalid", "192.168.1.5", ""}, {"toko.public.invalid", "10.0.0.5", ""}, {"toko.public.invalid", "172.16.3.4", ""}, // home
		{"toko.public.invalid", "fd12:3456::1", ""}, {"toko.public.invalid", "169.254.3.4", ""}, {"toko.public.invalid", "fe80::1", ""},
		{"toko.public.invalid", "0.0.0.0", ""}, {"toko.public.invalid", "bukan-ip", ""}, {"toko.public.invalid", "", ""},
	} {
		c := newCounter()
		for i := range 30 {
			c.test(x.host, x.ip, fmt.Sprint("/", i), testNow)
		}
		if got := over(c); got != x.want {
			t.Errorf("%s from %s: %q, want %q", x.host, x.ip, got, x.want)
		}
	}
}

func TestAnAppThatAsksForOnePageAgainAndAgainIsNoAttacker(t *testing.T) {
	c := newCounter()
	for i := range 500 {
		c.test("toko.public.invalid", "203.0.113.7", fmt.Sprint("/api/cari?q=select", i%5), testNow-int64(i%200))
	}
	if got := over(c); got != "" || c.total != 5 {
		t.Errorf("%q, %d signs", got, c.total)
	}
	for i := range 500 { // a missing page is one sign, whatever comes after it; another missing page is another one
		c.see(&line{T: testNow, Host: "toko.public.invalid", IP: "203.0.113.8", U: fmt.Sprintf("/api/hitung%d?_=%d", i%3, i), S: 404}, "toko", testNow)
	}
	if got := over(c); got != "" || c.total != 8 {
		t.Errorf("%q, %d signs", got, c.total)
	}
	for range 19 {
		c.see(&line{T: testNow, Host: "toko.public.invalid", IP: "203.0.113.9", U: "/login", S: 302, Q: 1}, "toko", testNow)
	}
	if got := over(c); got != "" {
		t.Fatal(got)
	}
	c.see(&line{T: testNow, Host: "toko.public.invalid", IP: "203.0.113.9", U: "/login", S: 302, Q: 1}, "toko", testNow)
	if got := over(c); got != "203.0.113.9" {
		t.Errorf("a failed login counts each time: %q", got)
	}
}

func TestOnlyTheLastFiveMinutesCount(t *testing.T) {
	c := newCounter()
	for i := range 37 { // one every 16 seconds: 19 in five minutes
		c.test("toko.public.invalid", "203.0.113.7", fmt.Sprint("/", i), testNow-599+int64(i)*16)
	}
	if got := over(c); got != "" {
		t.Errorf("slow: %q", got)
	}
	c = newCounter()
	for i := range 40 {
		c.test("toko.public.invalid", "203.0.113.7", fmt.Sprint("/", i), testNow-601)
	}
	if c.total != 0 {
		t.Error("lines from before the panel was started")
	}
	for i := range 20 {
		c.test("toko.public.invalid", "203.0.113.7", fmt.Sprint("/", i), testNow-590+int64(i))
	}
	if got := over(c); got != "203.0.113.7" {
		t.Errorf("a burst that is read a little late still counts: %q", got)
	}
}

func TestANewLimitOnlyLooksAtTheLastFiveMinutes(t *testing.T) {
	c := newCounter()
	for i := range 12 {
		c.test("toko.public.invalid", "203.0.113.7", fmt.Sprint("/.env?", i), testNow-int64(i%2)*200) // six now, six before
	}
	if c.tidy(10, testNow+150); over(c) != "" {
		t.Errorf("six signs are older than five minutes: %s", over(c))
	}
	for i := range 4 {
		c.test("toko.public.invalid", "203.0.113.7", fmt.Sprint("/.git?", i), testNow)
	}
	if over(c) != "203.0.113.7" {
		t.Error("ten in five minutes")
	}
	if c.tidy(20, testNow); over(c) != "" {
		t.Errorf("let go again: %s", over(c))
	}
	for i := range 10 {
		c.test("toko.public.invalid", "203.0.113.7", fmt.Sprint("/.svn?", i), testNow)
	}
	if over(c) != "203.0.113.7" || c.total != 20 {
		t.Errorf("what was counted stays: %q, %d", over(c), c.total)
	}
}

func TestTheSignsOfARemovedSiteAreForgotten(t *testing.T) {
	c := newCounter()
	for i := range 15 {
		c.test("toko.public.invalid", "203.0.113.7", fmt.Sprint("/", i), testNow)
		c.test("blog.public.invalid", "203.0.113.7", fmt.Sprint("/", i), testNow)
		c.test("toko.public.invalid", "203.0.113.8", fmt.Sprint("/", i), testNow)
	}
	c.forget("toko")
	if got := over(c); got != "" || c.total != 15 || len(c.by) != 1 {
		t.Errorf("%q %d %d", got, c.total, len(c.by))
	}
	c.drop("203.0.113.7")
	if c.total != 0 || c.order.Len() != 0 {
		t.Errorf("%d %d", c.total, c.order.Len())
	}
}

// check counts again from scratch what the counter holds.
func (c *counter) check(t *testing.T) {
	t.Helper()
	signs, bytes := 0, 0
	for el := c.order.Front(); el != nil; el = el.Next() {
		for _, x := range el.Value.(*suspect).signs {
			signs, bytes = signs+1, bytes+len(x.Path)
		}
	}
	if signs != c.total || bytes != c.bytes || len(c.by) != c.order.Len() {
		t.Errorf("%d signs instead of %d, %d bytes instead of %d, %d addresses and %d", c.total, signs, c.bytes, bytes, len(c.by), c.order.Len())
	}
	if len(c.by) > maxSuspects || c.total > maxSigns || c.bytes > maxPages+maxSignURL || len(c.due) > maxDue {
		t.Errorf("too large: %d addresses, %d signs, %d bytes, %d over the limit", len(c.by), c.total, c.bytes, len(c.due))
	}
}

func heap() float64 {
	runtime.GC()
	var m runtime.MemStats
	runtime.ReadMemStats(&m)
	return float64(m.HeapAlloc) / (1 << 20)
}

func TestTheCounterStaysSmallUnderAFlood(t *testing.T) {
	long := strings.Repeat("a", 4000)
	flood := func(addresses, pages int) (c *counter, mb float64) {
		before := heap()
		c = newCounter()
		for i := range addresses * pages { // in turn
			n := i % addresses
			c.test("toko.public.invalid", fmt.Sprintf("198.18.%d.%d", n/250, n%250), fmt.Sprint("/", i, long), testNow)
			if i%50_000 == 0 {
				c.check(t)
			}
		}
		c.check(t)
		mb = heap() - before
		t.Logf("%d addresses with %d pages: %d counted, %d signs, %d over the limit, %.0f MB", addresses, pages, len(c.by), c.total, len(c.due), mb)
		return c, mb
	}
	c, mb := flood(maxSuspects, 25)
	if len(c.due) != maxDue || c.lost != 0 || mb > 120 {
		t.Errorf("%d over the limit, lost %d, %.0f MB", len(c.due), c.lost, mb)
	}
	c.tidy(20, testNow+signWindow)
	c.check(t)
	if len(c.by) > maxDue {
		t.Errorf("%d addresses are left after five quiet minutes", len(c.by))
	}
	// More addresses than fit: nobody gets to the limit, but it is known that this happened.
	if c, _ = flood(maxSuspects+5000, 25); c.lost != testNow {
		t.Error("the owner has to be told")
	}
}

// With room for too few signs, addresses that attack in turn pushed each other out, and nobody ever got to the limit.
func TestManyAddressesThatAttackInTurnAreStillCaught(t *testing.T) {
	c := newCounter()
	for i := range 20 {
		for j := range maxSuspects {
			c.test("toko.public.invalid", fmt.Sprintf("198.18.%d.%d", j/250, j%250), fmt.Sprint("/", i), testNow)
		}
	}
	if n := len(c.waiting()); n != maxDue {
		t.Fatalf("%d", n)
	}
	first := []string{}
	for _, s := range c.waiting() {
		first = append(first, s.key)
	}
	c.drop(first...)
	for j := range maxSuspects { // the next page of each: there is room for others now
		c.test("toko.public.invalid", fmt.Sprintf("198.18.%d.%d", j/250, j%250), "/lagi", testNow)
	}
	next := c.waiting()
	if len(next) != maxDue || slices.Contains(first, next[0].key) {
		t.Errorf("%d", len(next))
	}
	c.check(t)
}

// 200,000 requests from 50,000 addresses, as one round has to read them after an attack.
func TestALargeAttackIsReadInTime(t *testing.T) {
	dir := t.TempDir()
	st, err := store.OpenStore(filepath.Join(dir, "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	now := time.Unix(testNow, 0)
	a := &core.App{Store: st, Now: func() time.Time { return now }, LogDir: filepath.Join(dir, "log", "sites"), NginxDir: dir}
	if err := os.MkdirAll(a.LogDir, 0o755); err != nil {
		t.Fatal(err)
	}
	var b strings.Builder
	r := rand.New(rand.NewPCG(1, 2))
	for i := range 200_000 {
		n := r.IntN(50_000)
		fmt.Fprintf(&b, `{"t":%d.250,"h":"toko.public.invalid","ip":"198.%d.%d.%d","m":"GET","u":"/%d/.env?token=abc%d","s":403,"b":1,"d":0.001,"a":"Mozilla/5.0 (X11; Linux x86_64)","r":"secret","v":"block","l":"","f":"","c":"SG","p":0,"i":"abcd1234","q":0}`+"\n",
			testNow-200+i/1000, 18+n/62_500, n/250%250, n%250, i, i)
	}
	lines := strings.SplitAfter(b.String(), "\n")
	// Storing visits takes minutes under -race, and it is not what this is about: only a part goes all the way.
	if err := os.WriteFile(LogFile(a), []byte(strings.Join(lines[:10_000], "")), 0o600); err != nil {
		t.Fatal(err)
	}
	start := time.Now()
	if err := Collect(a); err != nil {
		t.Fatal(err)
	}
	stored := time.Since(start)
	c := guardOf(a).count
	if c.check(t); c.total != 10_000 {
		t.Errorf("%d signs: every line of the log goes to the counter", c.total)
	}
	parsed := make([]line, 0, len(lines))
	for _, s := range lines {
		if l, _, ok := parseLine([]byte(s)); ok {
			parsed = append(parsed, *l)
		}
	}
	before := heap()
	c, start = newCounter(), time.Now()
	for i := range parsed {
		c.see(&parsed[i], "toko", testNow)
	}
	alone := time.Since(start)
	mb := heap() - before
	t.Logf("%d lines counted in %v; %d addresses, %d signs, %.1f MB. 10000 lines read and stored in %v", len(parsed), alone.Round(time.Millisecond), len(c.by), c.total, mb, stored.Round(time.Millisecond))
	if len(parsed) != 200_000 || alone > 5*time.Second || mb > 100 {
		t.Error("too slow or too large")
	}
	runtime.KeepAlive(c)
	runtime.KeepAlive(parsed)
}
