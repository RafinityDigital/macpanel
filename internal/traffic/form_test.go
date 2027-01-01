package traffic

import (
	"bufio"
	"cmp"
	"encoding/json"
	"fmt"
	"maps"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

func nobody(string) bool { return false }

func met(field, kind string, ids ...int) []bodyRule {
	out := []bodyRule{}
	for _, id := range ids {
		out = append(out, bodyRule{ID: id, K: kind, F: []string{field}, S: 5})
	}
	return out
}

func sent(ip, page string, at int64, r ...bodyRule) *bodyRow {
	return &bodyRow{T: at, Site: "toko", ID: fmt.Sprint(ip, page, at, r), IP: ip, U: page, V: "would", N: 5 * len(r), R: r}
}

func (c *counter) signsOf(ip string) int {
	if el := c.by[ip]; el != nil {
		return len(el.Value.(*suspect).signs)
	}
	return 0
}

func counterOf(limit int) *counter {
	c := newCounter()
	c.limit = limit
	return c
}

// The log of the visits and what was found in forms are read by two loops, in any order, and a new limit may come after both.
func TestTheOrderOfReadingDoesNotMatter(t *testing.T) {
	const ip = "203.0.113.7"
	forms := func(c *counter) {
		for i := range 4 {
			c.form(sent(ip, "/", testNow, met("message", "sqli", 942100+i)...), nil, testNow, nobody)
		}
	}
	visits := func(c *counter) {
		for i := range 6 {
			c.test("toko.public.invalid", ip, fmt.Sprintf("/old%d/.env", i), testNow)
		}
	}
	limit := func(c *counter) { c.tidy(10, testNow) }
	for i, steps := range [][]func(*counter){{forms, visits, limit}, {visits, forms, limit}, {visits, limit, forms}, {forms, limit, visits}, {limit, forms, visits}} {
		c := counterOf(20)
		for _, f := range steps {
			f(c)
		}
		if over(c) != ip || c.signsOf(ip) != 10 {
			t.Errorf("order %d: %q, %d signs", i, over(c), c.signsOf(ip))
		}
	}
}

func TestWhichFormIsASign(t *testing.T) {
	const ip, page = "203.0.113.7", "/tulisan/simpan"
	xss := met("isi", "xss", 941100)
	for name, x := range map[string]struct {
		row   func(*bodyRow)
		allow []bodyAllow
		want  int
	}{
		"logged":          {func(*bodyRow) {}, nil, 1},
		"refused":         {func(r *bodyRow) { r.V = "block" }, nil, 1},
		"below the limit": {func(r *bodyRow) { r.V = "log" }, nil, 0},
		"not checked":     {func(r *bodyRow) { r.V, r.Why = "skip", "big" }, nil, 0},
		"no rule":         {func(r *bodyRow) { r.R = nil }, nil, 0},
		"in a long text":  {func(r *bodyRow) { r.R = append([]bodyRule{}, r.R...); r.R[0].L = true }, nil, 0},
		"also in a short one": {func(r *bodyRow) {
			r.R = append([]bodyRule{{ID: 941160, K: "xss", F: []string{"isi"}, S: 5, L: true}}, r.R...)
		}, nil, 1},
		"from before the start":      {func(r *bodyRow) { r.T = testNow - signLate - 1 }, nil, 0},
		"at home":                    {func(r *bodyRow) { r.IP = "192.168.1.5" }, nil, 0},
		"through Tailscale":          {func(r *bodyRow) { r.IP = "100.64.0.1" }, nil, 0},
		"no address":                 {func(r *bodyRow) { r.IP = "" }, nil, 0},
		"allowed":                    {func(*bodyRow) {}, []bodyAllow{{941100, page, "isi"}}, 0},
		"allowed below this address": {func(*bodyRow) {}, []bodyAllow{{941100, "/tulisan/*", ""}}, 0},
		"a page that is not checked": {func(*bodyRow) {}, []bodyAllow{{0, page, ""}}, 0},
		"another field is allowed":   {func(*bodyRow) {}, []bodyAllow{{941100, page, "judul"}}, 1},
		"what is left is too little": {func(r *bodyRow) {
			r.N, r.R = 8, append(r.R, bodyRule{ID: 920300, K: "protocol", F: []string{"isi"}, S: 3})
		}, []bodyAllow{{941100, page, "isi"}}, 0},
	} {
		c, r := counterOf(20), sent(ip, page, testNow, xss...)
		x.row(r)
		c.form(r, x.allow, testNow, nobody)
		if c.total != x.want {
			t.Errorf("%s: %d signs, want %d", name, c.total, x.want)
		}
	}
}

func TestOnlyANewKindOfFindingIsASign(t *testing.T) {
	const ip = "203.0.113.7"
	c := counterOf(20)
	step := func(want int, what string, r *bodyRow) {
		t.Helper()
		if c.form(r, nil, testNow, nobody); c.signsOf(ip) != want {
			t.Errorf("%s: %d signs, want %d", what, c.signsOf(ip), want)
		}
	}
	step(1, "the first", sent(ip, "/a", testNow-200, met("isi", "xss", 941100, 941160)...))
	step(1, "again", sent(ip, "/a", testNow-199, met("isi", "xss", 941160, 941100)...))
	step(1, "one of the two", sent(ip, "/a", testNow-198, met("isi", "xss", 941100)...))
	step(1, "in another field", sent(ip, "/a", testNow-197, met("judul", "xss", 941100)...))
	step(1, "on another page", sent(ip, "/b", testNow-196, met("isi", "xss", 941100)...))
	step(2, "two new ones in one request are one sign", sent(ip, "/c", testNow-195, append(met("isi", "xss", 941110), met("judul", "sqli", 942100)...)...))
	step(2, "and both are known then", sent(ip, "/c", testNow-194, met("judul", "sqli", 942100)...))
	step(3, "a new one next to known ones", sent(ip, "/c", testNow-193, met("isi", "xss", 941100, 941110, 941120)...))
	none := met("isi", "xss", 941100, 941130)
	none[1].S = 0
	step(3, "a rule that weighs nothing", sent(ip, "/c", testNow-192, none...))
	if x := c.by[ip].Value.(*suspect).signs[1].form; x.name != "isi" || fmt.Sprint(x.rules, x.met) != "[941110] [941110 942100]" {
		t.Errorf("%+v", x)
	}
	c.form(sent(ip, "/a", testNow+101, met("isi", "xss", 941100, 941160)...), nil, testNow+101, nobody)
	if n := c.signsOf(ip); n != 3 { // the first one is more than five minutes old, but 941160 was only in that one
		t.Errorf("after five minutes: %d", n)
	}

	// One request that looks like an attack both in its address and in its contents.
	for _, order := range []string{"log first", "form first"} {
		c = counterOf(20)
		r := sent(ip, "/cari", testNow, met("q", "sqli", 942100)...)
		l := &line{T: testNow, Host: "toko.public.invalid", IP: ip, U: "/cari?q=x", S: 200, R: "sqli", V: "log", I: r.ID}
		if order == "log first" {
			c.see(l, "toko", testNow)
			c.form(r, nil, testNow, nobody)
		} else {
			c.form(r, nil, testNow, nobody)
			c.see(l, "toko", testNow)
		}
		if c.total != 1 {
			t.Errorf("%s: %d signs", order, c.total)
		}
	}
}

// Somebody writes in an editor that saves by itself: many pages, fields and requests, and the same few findings in all of them. Then somebody who meets a new rule
// every ten seconds, for as long as he writes, and somebody whose articles are long.
func TestWritingArticlesBlocksNobody(t *testing.T) {
	for _, limit := range core.GuardLimits {
		c := counterOf(limit)
		for i := range 3000 {
			at, ids := testNow+int64(i/5), []int{941100 + i%9, 941100 + i/7%9, 941100 + i/2%9}
			c.form(sent("203.0.113.7", fmt.Sprint("/tulisan/", string(rune('a'+i%26)), "/simpan"), at, met(fmt.Sprint("bagian", string(rune('a'+i%5))), "xss", ids...)...), nil, at, nobody)
			if got := over(c); got != "" {
				t.Fatalf("limit %d: blocked after %d requests", limit, i+1)
			}
		}
		for i := range 200 {
			at := testNow + int64(i)*10
			c.form(sent("203.0.113.8", "/tulisan/simpan", at, met("isi", "xss", 941000+i)...), nil, at, nobody)
		}
		if got, n := over(c), c.signsOf("203.0.113.8"); got != "" || n != 30 {
			t.Errorf("limit %d: %d signs, blocked %q", limit, n, got)
		}
		for i := range 200 {
			r := met("isi", "xss", 941000+i)
			r[0].L = true
			c.form(sent("203.0.113.9", "/tulisan/simpan", testNow+int64(i), r...), nil, testNow+int64(i), nobody)
		}
		if got, n := over(c), c.signsOf("203.0.113.9"); got != "" || n != 0 {
			t.Errorf("limit %d, long: %d signs, blocked %q", limit, n, got)
		}
		c.check(t)
	}
}

func TestTryingManyThingsBlocks(t *testing.T) {
	kinds := []string{"sqli", "xss", "rce", "lfi"}
	for _, limit := range core.GuardLimits {
		for _, every := range []int64{1, 9} { // all in one field of one page; ten of them take 9 or 81 seconds
			c := counterOf(limit)
			for i := range 30 {
				at := testNow + int64(i/2)*every
				if i%2 == 0 { // every second request brings nothing new
					c.form(sent("203.0.113.7", "/kontak", at, met("pesan", kinds[i/2%4], 930000+i/2)...), nil, at, nobody)
				} else {
					c.form(sent("203.0.113.7", "/kontak", at, met("pesan", "sqli", 930000)...), nil, at, nobody)
				}
				if n := len(c.waiting()); (n == 1) != (i/2+1 >= formBurst) {
					t.Fatalf("limit %d, every %d seconds: after %d requests %d blocked", limit, every, i+1, n)
				}
			}
		}
		c := counterOf(limit)
		for i := range formBurst {
			k := i % len(kinds)
			c.form(sent("203.0.113.7", fmt.Sprint("/halaman-", string(rune('a'+i))), testNow+int64(i), met("q", kinds[k], 930000+i)...), nil, testNow+int64(i), nobody)
		}
		why, sites, signs := c.waiting()[0].sum()
		if why != core.SignForm || fmt.Sprint(sites) != "[toko]" || len(signs) != formBurst || signs[0].Path != "/halaman-a" || signs[0].Field != "q" || signs[0].Kind != "sqli" || signs[0].Status != 0 {
			t.Errorf("%s %v %+v", why, sites, signs[0])
		}
		c.check(t)
	}
	// Together with the other signs, forms are no more than half of what is needed.
	for _, limit := range core.GuardLimits {
		c := counterOf(limit)
		for i := range limit/2 + 5 {
			at := testNow - 295 + int64(i)*10
			c.form(sent("203.0.113.7", "/kontak", at, met("q", "sqli", 942100+i)...), nil, at, nobody)
		}
		for i := range limit - limit/2 {
			if got := over(c); got != "" {
				t.Errorf("limit %d: blocked with only %d other signs", limit, i)
			}
			c.test("toko.public.invalid", "203.0.113.7", fmt.Sprint("/.env?", i), testNow)
		}
		if over(c) == "" {
			t.Errorf("limit %d: half forms and half secret files", limit)
		}
		c.check(t)
	}
}

func TestWhatTheOwnerAllowsIsTakenBack(t *testing.T) {
	c := counterOf(10)
	for i := range 6 {
		c.form(sent("203.0.113.7", "/tulisan/simpan", testNow, met("isi", "xss", 941100+i)...), nil, testNow, nobody)
	}
	for i := range 5 {
		c.test("toko.public.invalid", "203.0.113.7", fmt.Sprint("/", i), testNow)
	}
	if over(c) == "" {
		t.Fatal("ten signs")
	}
	c.excuse("blog", []bodyAllow{{941100, "/tulisan/simpan", ""}})
	c.excuse("toko", []bodyAllow{{942100, "/tulisan/simpan", ""}, {941100, "/lain", ""}})
	if over(c) == "" {
		t.Error("something else was allowed")
	}
	c.excuse("toko", []bodyAllow{{941100, "/tulisan/simpan", ""}})
	if over(c) == "" || c.total != 10 {
		t.Errorf("five forms and five others are left: %d signs", c.total)
	}
	c.excuse("toko", []bodyAllow{{941101, "/tulisan/simpan", ""}})
	if got := over(c); got != "" || c.total != 9 {
		t.Errorf("still waiting to be blocked: %q, %d signs", got, c.total)
	}
	c.check(t)
}

// ---------- what ordinary visitors send ----------

const nextDay = testNow + 24*3600

// learn: three visitors who do nothing else, on two days.
func learn(c *counter, page string, r ...bodyRule) {
	for i, at := range []int64{testNow, testNow, nextDay} {
		c.form(sent(fmt.Sprint("198.51.100.", i+1), page, at, r...), nil, at, nobody)
	}
}

func isUsual(c *counter, page, field, kind string) bool {
	return c.usual("toko", &bodyGroup{Page: page, Field: field, Kind: kind})
}

func TestWhatOrdinaryVisitorsSendIsNoSign(t *testing.T) {
	const page = "/tulisan/simpan"
	xss := met("isi", "xss", 941100)
	c := counterOf(10)
	learn(c, page, xss...)
	if !isUsual(c, page, "isi", "xss") || isUsual(c, page, "isi", "sqli") || isUsual(c, page, "judul", "xss") || isUsual(c, "/lain", "isi", "xss") {
		t.Error("only this kind in this field of this page")
	}
	c = counterOf(10)
	learn(c, page, xss...)
	c.form(sent("203.0.113.7", page, nextDay, met("isi", "xss", 941100, 941160)...), nil, nextDay, nobody)
	if n := c.signsOf("203.0.113.7"); n != 0 {
		t.Errorf("the same kind: %d signs", n)
	}
	c.form(sent("203.0.113.7", page, nextDay, append(met("isi", "xss", 941100), met("isi", "sqli", 942100)...)...), nil, nextDay, nobody)
	if n := c.signsOf("203.0.113.7"); n != 1 {
		t.Errorf("another kind next to it: %d signs", n)
	}

	for name, visits := range map[string][]struct {
		ip string
		at int64
	}{
		"two visitors":         {{"198.51.100.1", testNow}, {"198.51.100.2", nextDay}, {"198.51.100.1", nextDay + 1}},
		"one day":              {{"198.51.100.1", testNow}, {"198.51.100.2", testNow + 1}, {"198.51.100.3", testNow + 2}, {"198.51.100.4", testNow + 3}},
		"one home, many times": {{"2001:db8:1:2::1", testNow}, {"2001:db8:1:2::2", nextDay}, {"2001:db8:1:2::3", nextDay}, {"2001:db8:1:2::4", nextDay}},
	} {
		c := counterOf(10)
		for _, v := range visits {
			c.form(sent(v.ip, page, v.at, xss...), nil, v.at, nobody)
		}
		if isUsual(c, page, "isi", "xss") {
			t.Errorf("%s: not enough to call it ordinary", name)
		}
	}

	// Whoever did something else as well says nothing, whether that came before or after it, and neither does somebody who was blocked lately.
	other := map[string]func(c *counter, ip string, at int64){
		"a secret file": func(c *counter, ip string, at int64) {
			c.see(&line{T: float64(at), Host: "toko.public.invalid", IP: ip, U: "/.env", S: 403, R: "secret", V: "block"}, "toko", at)
		},
		"another field": func(c *counter, ip string, at int64) {
			c.form(sent(ip, page, at, met("judul", "xss", 941100)...), nil, at, nobody)
		},
		"both fields at once": func(c *counter, ip string, at int64) {
			c.form(sent(ip, page, at, append(met("judul", "xss", 941100), met("isi", "xss", 941100)...)...), nil, at, nobody)
		},
		"another field, and then this one again": func(c *counter, ip string, at int64) {
			c.form(sent(ip, page, at, xss...), nil, at, nobody)
			c.form(sent(ip, page, at, met("judul", "xss", 941100)...), nil, at, nobody)
			c.form(sent(ip, page, at+1, xss...), nil, at+1, nobody)
		},
		"another kind": func(c *counter, ip string, at int64) {
			c.form(sent(ip, page, at, met("isi", "rce", 932100)...), nil, at, nobody)
		},
	}
	for name, do := range other {
		for _, first := range []bool{true, false} {
			c := counterOf(10)
			for i, at := range []int64{testNow, testNow, nextDay} {
				ip := fmt.Sprint("198.51.100.", i+1)
				if first && i == 1 {
					do(c, ip, at)
				}
				c.form(sent(ip, page, at, xss...), nil, at, nobody)
				if !first && i == 1 {
					do(c, ip, at+1)
				}
			}
			if isUsual(c, page, "isi", "xss") {
				t.Errorf("%s, first %v: this visitor still counts", name, first)
			}
		}
	}
	c = counterOf(10)
	for i, at := range []int64{testNow, testNow, nextDay} {
		c.form(sent(fmt.Sprint("198.51.100.", i+1), page, at, xss...), nil, at, func(ip string) bool { return ip == "198.51.100.2" })
	}
	if isUsual(c, page, "isi", "xss") {
		t.Error("one of them was blocked lately")
	}
}

// An attacker with many addresses can make one kind in one field look ordinary. That takes away signs there and nothing else.
func TestManyAddressesOpenNothing(t *testing.T) {
	const page = "/masuk"
	c := counterOf(10)
	learn(c, page, met("email", "sqli", 942100)...)
	if !isUsual(c, page, "email", "sqli") {
		t.Fatal("this is about what happens after that")
	}
	row := sent("203.0.113.7", page, nextDay, met("email", "sqli", 942100)...)
	row.V = "block"
	if g, _, _ := groupBody([]bodyRow{*row}, nil); len(g) != 1 || g[0].Result != "block" || g[0].N != 1 {
		t.Errorf("it is still refused and written down: %+v", g)
	}
	for i := range formBurst {
		c.form(sent("203.0.113.7", fmt.Sprint("/h", string(rune('a'+i))), nextDay, met("q", "sqli", 942100+i)...), nil, nextDay, nobody)
	}
	if got := over(c); got != "203.0.113.7" {
		t.Errorf("other pages count as before: %q", got)
	}
	// Once one of the addresses attacks anything else, what it taught is forgotten, and the field counts again.
	c.test("toko.public.invalid", "198.51.100.1", "/.env", testNow)
	if isUsual(c, page, "email", "sqli") {
		t.Error("an attacker still says what is ordinary")
	}
}

func TestWhatIsKeptAboutOrdinaryInputIsLimited(t *testing.T) {
	c := counterOf(50)
	learn(c, "/tulisan/simpan", met("isi", "xss", 941100)...)
	for i := range 3 * maxUses {
		x, at := sent(fmt.Sprintf("198.18.%d.%d", i/250, i%250), "/x", nextDay+int64(i), met(fmt.Sprintf("k_%d", i), "xss", 941100)...), nextDay+int64(i)
		x.Site = fmt.Sprint("situs", i%20)
		if i < maxUses {
			x.Site = "toko"
		}
		c.form(x, nil, at, nobody)
		if n := len(c.uses.all); i == maxUses-1 && n != maxUsesEach || n > maxUses {
			t.Fatalf("%d fields after %d", n, i)
		}
	}
	if len(c.uses.all) != maxUses || !isUsual(c, "/tulisan/simpan", "isi", "xss") {
		t.Errorf("%d fields; what was known has to stay", len(c.uses.all))
	}
	for i := range 100 { // a form that many people use
		at := nextDay + int64(i)*3*3600
		c.form(sent(fmt.Sprint("192.0.2.", i), "/tulisan/simpan", at, met("isi", "xss", 941100)...), nil, at, nobody)
		if !isUsual(c, "/tulisan/simpan", "isi", "xss") {
			t.Fatalf("it is not known any more after %d visitors", i)
		}
	}
	n := 0
	for x, m := range c.uses.all {
		if n += len(m); len(m) > maxWitness {
			t.Errorf("%v: %d visitors", x, len(m))
		}
	}
	sum := 0
	for _, v := range c.uses.of {
		sum += v
	}
	if sum != n {
		t.Errorf("%d and %d", sum, n)
	}
}

func TestOrdinaryInputIsRememberedUntilTheSiteGoes(t *testing.T) {
	dir := t.TempDir()
	st, err := store.OpenStore(filepath.Join(dir, "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	now := time.Unix(nextDay, 0)
	open := func() (*core.App, *counter) { // the panel starts
		a := &core.App{Store: st, Now: func() time.Time { return now }, LogDir: filepath.Join(dir, "log", "sites"), NginxDir: dir}
		return a, guardOf(a).count
	}
	a, c := open()
	learn(c, "/tulisan/simpan", met("isi", "xss", 941100)...)
	keep := func() {
		t.Helper()
		if err := c.saveUses(a); err != nil {
			t.Fatal(err)
		}
	}
	keep()
	if a, c = open(); !isUsual(c, "/tulisan/simpan", "isi", "xss") {
		t.Fatal("forgotten after a restart")
	}
	rows := func() int {
		l, err := st.FormUses()
		if err != nil {
			t.Fatal(err)
		}
		return len(l)
	}
	if rows() != 3 {
		t.Errorf("%d rows", rows())
	}
	now = now.Add(time.Hour)
	if err := st.RemoveTraffic("toko", now.Unix()); err != nil {
		t.Fatal(err)
	}
	keep()
	if rows() != 0 || isUsual(c, "/tulisan/simpan", "isi", "xss") || len(c.uses.of) != 0 {
		t.Error("the site is gone, and a new one with its name starts anew")
	}
	learn(c, "/tulisan/simpan", met("isi", "xss", 941100)...)
	keep()
	now = now.AddDate(0, 0, defaultKeep+2)
	Tidy(a)
	keep()
	if rows() != 0 || len(c.uses.all) != 0 {
		t.Error("addresses of visitors are not kept longer than the visits")
	}
}

// ---------- measuring ----------

// TestCountARecord counts a record of `panel inspect` as the panel would, at every limit. It is for measuring, so it only runs with
//
//	MACPANEL_FORM_LOG=<file> [MACPANEL_SITES_LOG=<log of nginx>] go test ./internal/traffic -run TestCountARecord -v
//
// The time is the one in the file. MACPANEL_FORM_BLOCKED=0 (nobody may be blocked) or 1 (everybody has to be) makes it fail otherwise.
func TestCountARecord(t *testing.T) {
	file := os.Getenv("MACPANEL_FORM_LOG")
	if file == "" {
		t.Skip("MACPANEL_FORM_LOG is not set")
	}
	forms, visits := []bodyRow{}, []line{}
	eachLine(t, file, func(b []byte) {
		var x bodyRow
		if json.Unmarshal(b, &x) == nil && x.T > 0 {
			forms = append(forms, x)
		}
	})
	if f := os.Getenv("MACPANEL_SITES_LOG"); f != "" {
		eachLine(t, f, func(b []byte) {
			if l, _, ok := parseLine(b); ok {
				visits = append(visits, *l)
			}
		})
	}
	for _, limit := range core.GuardLimits {
		r := replay(forms, visits, limit)
		t.Logf("limit %d: %d of %d visitors blocked", limit, len(r.blocked), len(r.seen))
		for _, ip := range slices.Sorted(maps.Keys(r.seen)) {
			state := "not blocked"
			if n, ok := r.blocked[ip]; ok {
				state = fmt.Sprintf("blocked at request %d", n)
			}
			t.Logf("  %s: %d requests that a site in Block refuses, at most %d signs, %s", ip, r.seen[ip], r.most[ip], state)
		}
		switch want := os.Getenv("MACPANEL_FORM_BLOCKED"); {
		case want == "0" && len(r.blocked) > 0, want == "1" && len(r.blocked) < len(r.seen):
			t.Errorf("limit %d: %d of %d blocked", limit, len(r.blocked), len(r.seen))
		}
	}
}

func eachLine(t *testing.T, file string, f func([]byte)) {
	t.Helper()
	h, err := os.Open(file)
	if err != nil {
		t.Fatal(err)
	}
	defer h.Close()
	s := bufio.NewScanner(h)
	s.Buffer(nil, 1<<20)
	for s.Scan() {
		f(s.Bytes())
	}
	if err := s.Err(); err != nil {
		t.Fatal(err)
	}
}

type replayed struct {
	seen, most map[string]int // by visitor: requests that would be refused, and the most signs at one time
	blocked    map[string]int // after how many of those
}

func replay(forms []bodyRow, visits []line, limit int) replayed {
	r := replayed{map[string]int{}, map[string]int{}, map[string]int{}}
	c := counterOf(limit)
	type step struct {
		at  int64
		run func()
		ip  string
	}
	steps := []step{}
	for i := range forms {
		x := &forms[i]
		steps = append(steps, step{x.T, func() {
			if x.V == "would" || x.V == "block" {
				r.seen[stranger(x.IP)]++
			}
			c.form(x, nil, x.T, nobody)
		}, stranger(x.IP)})
	}
	for i := range visits {
		l := &visits[i]
		site, _, _ := strings.Cut(l.Host, ".")
		steps = append(steps, step{int64(l.T), func() { c.see(l, site, int64(l.T)) }, stranger(l.IP)})
	}
	slices.SortStableFunc(steps, func(x, y step) int { return cmp.Compare(x.at, y.at) })
	last := int64(0)
	for _, s := range steps {
		if s.at >= last+10 {
			c.tidy(limit, s.at)
			last = s.at
		}
		if _, ok := r.blocked[s.ip]; s.ip == "" || ok {
			continue
		}
		s.run()
		r.most[s.ip] = max(r.most[s.ip], c.signsOf(s.ip))
		for _, x := range c.waiting() {
			r.blocked[x.key] = r.seen[x.key]
			c.drop(x.key)
		}
	}
	return r
}

func TestARecordIsCountedLikeInThePanel(t *testing.T) {
	forms := []bodyRow{}
	for i := range 40 {
		forms = append(forms, *sent("203.0.113.7", "/kontak", testNow+int64(i), met("q", "sqli", 942100+i)...),
			*sent("203.0.113.8", fmt.Sprint("/h", string(rune('a'+i%26))), testNow+int64(i), met("isi", "xss", 941100+i%8)...))
	}
	for _, limit := range core.GuardLimits {
		if r := replay(forms, nil, limit); fmt.Sprint(r.blocked) != "map[203.0.113.7:10]" || r.seen["203.0.113.8"] != 40 || r.most["203.0.113.8"] != 8 {
			t.Errorf("limit %d: %+v", limit, r)
		}
	}
}
