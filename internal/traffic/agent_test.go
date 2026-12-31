package traffic

import (
	"compress/gzip"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

func TestParseAgent(t *testing.T) {
	const webkit = " AppleWebKit/537.36 (KHTML, like Gecko) "
	for ua, want := range map[string]agent{
		"Mozilla/5.0 (X11; Linux x86_64)" + webkit + "Chrome/147.0.0.0 Safari/537.36":                           {"", "Chrome", "Linux", "desktop"},
		"Mozilla/5.0 (Windows NT 10.0; Win64; x64)" + webkit + "Chrome/147.0.0.0 Safari/537.36 Edg/147.0":       {"", "Edge", "Windows", "desktop"},
		"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/27.0 Safari/605.1.15":     {"", "Safari", "macOS", "desktop"},
		"Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:150.0) Gecko/20100101 Firefox/150.0":                  {"", "Firefox", "macOS", "desktop"},
		"Mozilla/5.0 (iPhone; CPU iPhone OS 27_1 like Mac OS X) CriOS/147.0 Mobile/15E148 Safari/604.1":         {"", "Chrome", "iOS", "phone"},
		"Mozilla/5.0 (Linux; Android 16; SM-S931B)" + webkit + "SamsungBrowser/29.0 Chrome/136 Mobile Safari/5": {"", "Samsung Internet", "Android", "phone"},
		"Mozilla/5.0 (Linux; Android 16; SM-X910)" + webkit + "Chrome/147.0.0.0 Safari/537.36":                  {"", "Chrome", "Android", "tablet"},
		"Mozilla/5.0": {"", "?", "?", "?"},
		"Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)":            {Bot: "Googlebot"},
		"Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.3)":          {Bot: "OpenAI"},
		"Mozilla/5.0 (X11; Linux x86_64)" + webkit + "HeadlessChrome/147.0.0.0 Safari/537.36": {Bot: "Headless Chrome"},
		"Mozilla/5.0 (compatible; FooBot/1.0)":                                                {Bot: "?"}, "curl/8.7.1": {Bot: "curl"}, "python-requests/2.32": {Bot: "Python"}, "": {Bot: "?"}, "apa saja": {Bot: "?"},
	} {
		if got := parseAgent(ua); got != want {
			t.Errorf("%q: %+v", ua, got)
		}
	}
}

func TestEveryMomentHasItsColumn(t *testing.T) {
	jakarta := time.FixedZone("WIB", 7*3600)
	now := time.Date(2026, 12, 28, 16, 30, 0, 0, jakarta)
	for n, want := range map[int][2]string{1: {"28 Dec 00:00", "28 Dec 16:00"}, 7: {"22 Dec 00:00", "28 Dec 00:00"}, 30: {"29 Nov 00:00", "28 Dec 00:00"}, 90: {"29 Sep 00:00", "22 Dec 00:00"}, 365: {"01 Jan 00:00", "01 Dec 00:00"}} {
		p := newPeriod(n, now)
		first, last := time.Unix(p.starts[0], 0).In(jakarta), time.Unix(p.starts[len(p.starts)-1], 0).In(jakarta)
		if got := [2]string{first.Format("02 Jan 15:04"), last.Format("02 Jan 15:04")}; got != want || p.starts[0] != p.since {
			t.Errorf("%d: %v", n, got)
		}
		if p.n < 365 && now.Unix()-p.since > p.since-p.back {
			t.Errorf("%d: the period before it is shorter, so the comparison always says that there are more visits", n)
		}
		for i, s := range p.starts {
			if p.column(s) != i || p.column(s+3599) != i || i > 0 && p.column(s-1) != i-1 {
				t.Errorf("%d: column %d", n, i)
			}
		}
	}
	if got := len(newPeriod(90, now).starts); got != 13 {
		t.Error(got)
	}
}

func logged(t *testing.T) (*core.App, func(name, site, path string)) {
	t.Helper()
	s, err := store.OpenStore(filepath.Join(t.TempDir(), "panel.db"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = s.DB.Close() })
	now := time.Now()
	a := &core.App{Store: s, LogDir: filepath.Join(t.TempDir(), "sites"), Now: func() time.Time { return now }}
	return a, func(name, site, path string) {
		t.Helper()
		f, err := os.OpenFile(name, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
		if err != nil {
			t.Fatal(err)
		}
		defer f.Close()
		if _, err := fmt.Fprintf(f, `{"t":%d.5,"h":"%s.lab","ip":"203.0.113.5","m":"GET","u":"%s","s":200,"b":1,"d":0.1,"a":"Mozilla/5.0","p":1}`+"\n", now.Unix(), site, path); err != nil {
			t.Fatal(err)
		}
	}
}

func requests(t *testing.T, a *core.App, site string) (n int64) {
	t.Helper()
	if err := a.Store.DB.QueryRow("SELECT COALESCE(SUM(req),0) FROM traffic WHERE site=?", site).Scan(&n); err != nil {
		t.Fatal(err)
	}
	return n
}

// The log goes on while it is cut. What nginx wrote after the last count was taken for counted, so those visits were in no statistic.
func TestVisitsDuringTheCutAreCounted(t *testing.T) {
	a, visit := logged(t)
	f := LogFile(a)
	visit(f, "blog", "/satu")
	visit(f, "toko", "/satu")
	if err := Collect(a); err != nil {
		t.Fatal(err)
	}
	visit(f, "blog", "/dua")
	visit(f, "toko", "/dua")
	visit(f, "toko", "/tiga")
	if err := rewrite(a, f, func(l []byte) bool { return siteOf(l) != "blog" }); err != nil {
		t.Fatal(err)
	}
	visit(f, "toko", "/empat")
	for range 2 {
		if err := Collect(a); err != nil {
			t.Fatal(err)
		}
	}
	if n := requests(t, a, "toko"); n != 4 {
		t.Errorf("%d visits, want 4", n)
	}
	b, err := os.ReadFile(f)
	if err != nil || strings.Count(string(b), "\n") != 4 || strings.Contains(string(b), "blog") {
		t.Errorf("%v %s", err, b)
	}
}

// The last seconds of a removed site were still in the log: it came back in the list of sites, and a new site with its name showed the requests of the old one.
func TestARemovedSiteDoesNotComeBack(t *testing.T) {
	a, visit := logged(t)
	f, now := LogFile(a), a.Now()
	visit(f, "toko", "/satu")
	_ = Collect(a)
	visit(f, "toko", "/dua")
	visit(f, "toko-2", "/dua")
	if err := a.Store.RemoveTraffic("toko", now.Unix()); err != nil {
		t.Fatal(err)
	}
	_ = Collect(a)
	if x, y := requests(t, a, "toko"), requests(t, a, "toko-2"); x != 0 || y != 1 {
		t.Errorf("toko %d, toko-2 %d", x, y)
	}
	if got := recentRequests(a, "toko"); len(got) != 0 {
		t.Errorf("%+v", got)
	}
	now = now.Add(time.Minute)
	a.Now = func() time.Time { return now }
	if err := os.WriteFile(f, []byte(strings.ReplaceAll(`{"t":T.5,"h":"toko.lab","ip":"203.0.113.5","m":"GET","u":"/baru","s":200,"b":1,"d":0.1,"a":"","p":1}`+"\n", "T", fmt.Sprint(now.Unix()))), 0o600); err != nil {
		t.Fatal(err)
	}
	_ = Collect(a)
	if n := requests(t, a, "toko"); n != 1 || len(recentRequests(a, "toko")) != 1 {
		t.Errorf("the new site with the same name: %d", n)
	}
	if err := a.Store.RemoveTraffic("blog", now.AddDate(0, 0, 40).Unix()); err != nil || len(a.Store.TrafficGone()) != 1 {
		t.Errorf("%v %v", err, a.Store.TrafficGone())
	}
}

// At night a large log is emptied. The list of recent visitors, from which addresses are blocked, was empty in the morning.
func TestRecentRequestsReachIntoTheRotatedCopy(t *testing.T) {
	a, visit := logged(t)
	f := LogFile(a)
	pack := func(name string, paths ...string) {
		t.Helper()
		_ = os.Remove(f)
		for _, p := range paths {
			visit(f, "toko", p)
		}
		b, err := os.ReadFile(f)
		if err != nil {
			t.Fatal(err)
		}
		h, err := os.Create(f + name)
		if err != nil {
			t.Fatal(err)
		}
		z := gzip.NewWriter(h)
		_, _ = z.Write(b)
		if z.Close() != nil || h.Close() != nil {
			t.Fatal("not written")
		}
		_ = os.Remove(f)
	}
	pack(".20260101-031000.gz", "/lama")
	pack(".20260102-031000.gz", "/satu", "/dua")
	visit(f, "toko", "/tiga")
	got := ""
	for _, r := range recentRequests(a, "") {
		got += r.Path
	}
	if got != "/tiga/dua/satu" {
		t.Error(got)
	}
	if v := recentVisitors(a, nil); len(v) != 1 || v[0].N != 3 {
		t.Errorf("%+v", v)
	}
	if b := lastCopy(a, 150); strings.Count(string(b), "\n") != 1 || !strings.HasPrefix(string(b), "{") {
		t.Errorf("only whole lines: %s", b)
	}
	if err := os.WriteFile(f+".20260103-031000.gz", []byte("rusak"), 0o600); err != nil {
		t.Fatal(err)
	}
	if n := len(recentRequests(a, "")); n != 1 {
		t.Errorf("a damaged copy is left out: %d", n)
	}
}

// What was found in forms has the addresses of visitors as well: it goes when the visits go, and stays private when it is written again.
func TestWhatWasFoundInFormsGoesWithTheVisits(t *testing.T) {
	a, _ := logged(t)
	if err := os.MkdirAll(filepath.Dir(a.FormsLog()), 0o700); err != nil {
		t.Fatal(err)
	}
	row := func(site string, days int) string {
		return fmt.Sprintf(`{"t":%d,"h":%q,"i":"00","ip":"203.0.113.5","m":"POST","u":"/kontak.php","v":"would","n":5,"why":"","r":[]}`+"\n", a.Now().AddDate(0, 0, -days).Unix(), site)
	}
	old := a.FormsLog() + ".20261220-031000.gz"
	put := func(text, packed string) {
		t.Helper()
		z, err := os.OpenFile(old, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0o600)
		if err != nil {
			t.Fatal(err)
		}
		w := gzip.NewWriter(z)
		_, err = w.Write([]byte(packed))
		if err := errors.Join(err, w.Close(), z.Close(), os.WriteFile(a.FormsLog(), []byte(text), 0o600)); err != nil {
			t.Fatal(err)
		}
	}
	read := func() (text, packed string) {
		t.Helper()
		b, err := os.ReadFile(a.FormsLog())
		if err != nil {
			t.Fatal(err)
		}
		z, err := os.Open(old)
		if err != nil {
			return string(b), "gone"
		}
		defer z.Close()
		if fi, _ := z.Stat(); fi.Mode().Perm() != 0o600 {
			t.Errorf("others may read it: %v", fi.Mode())
		}
		r, err := gzip.NewReader(z)
		if err != nil {
			t.Fatal(err)
		}
		p, _ := io.ReadAll(r)
		return string(b), string(p)
	}

	put(row("toko", 9)+row("toko", 2), row("toko", 20)+row("blog", 6))
	Tidy(a)
	if x, y := read(); x != row("toko", 2) || y != row("blog", 6) {
		t.Errorf("kept for 7 days: %q %q", x, y)
	}
	put(row("toko", 1)+row("toko-dua", 1), row("toko", 3)+row("blog", 3))
	if err := forget(a, "toko"); err != nil {
		t.Fatal(err)
	}
	if x, y := read(); x != row("toko-dua", 1) || y != row("blog", 3) {
		t.Errorf("one site: %q %q", x, y)
	}
	if err := forget(a, ""); err != nil {
		t.Fatal(err)
	}
	if x, y := read(); x != "" || y != "gone" {
		t.Errorf("all sites: %q %q", x, y)
	}
}
