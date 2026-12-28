package traffic

import (
	"testing"
	"time"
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
