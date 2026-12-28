package server_test

import (
	"bytes"
	"compress/gzip"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/traffic"
)

const (
	chromeLinux = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
	safariPhone = "Mozilla/5.0 (iPhone; CPU iPhone OS 27_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.1 Mobile/15E148 Safari/604.1"
)

type visit struct {
	at                                time.Time
	host, ip, uri, ua, from, cc, r, v string
	status, page                      int
}

func (x visit) String() string {
	return fmt.Sprintf(`{"t":%d.250,"h":"%s","ip":"%s","m":"GET","u":"%s","s":%d,"b":1000,"d":0.500,"a":"%s","r":"%s","v":"%s","l":"PASSED","f":"%s","c":"%s","p":%d}`+"\n",
		x.at.Unix(), x.host, x.ip, x.uri, x.status, x.ua, x.r, x.v, x.from, x.cc, x.page)
}

func write(t *testing.T, f string, b []byte) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(f), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(f, b, 0o644); err != nil {
		t.Fatal(err)
	}
}

func packed(s string) []byte {
	var b bytes.Buffer
	z := gzip.NewWriter(&b)
	_, _ = z.Write([]byte(s))
	_ = z.Close()
	return b.Bytes()
}

func unpacked(t *testing.T, f string) string {
	t.Helper()
	b, err := os.ReadFile(f)
	if err != nil {
		t.Fatal(err)
	}
	z, err := gzip.NewReader(bytes.NewReader(b))
	if err != nil {
		t.Fatal(err)
	}
	s, _ := io.ReadAll(z)
	return string(s)
}

type analytics struct {
	Requests, Views, Visitors, Blocked int64
	Before                             *struct {
		Requests, Views int64
		RequestsNow     int64 `json:"requests_now"`
	}
	Series []struct{ T, Req, Views int64 }
	Pages  []struct {
		Path     string
		N, Views int64
	}
	By map[string][]struct {
		Name string
		N    int64
	}
	Sites []struct {
		Site                          string
		Req, Views, Visitors, Blocked int64
	}
	Recent []struct {
		Site, Path, Agent, Rule, CC string
		Bot                         bool
	}
}

func TestAnalyticsOfAllSitesAndOfOne(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	now := o.App.Now()
	yesterday := now.Add(-26 * time.Hour)
	lines := []visit{
		{yesterday, "demo.lab", "198.51.100.1", "/", chromeLinux, "", "", "", "", 200, 1},
		{now, "demo.lab", "198.51.100.1", "/?utm=RAHASIA123", chromeLinux, "www.google.com", "", "", "", 200, 1},
		{now, "demo.lab", "198.51.100.1", "/app.js", chromeLinux, "", "", "", "", 200, 0},
		{now, "demo.public.invalid", "2001:db8::1", "/orders/12", safariPhone, "GOOGLE.com", "ID", "", "", 200, 1},
		{now, "demo.public.invalid", "2001:db8::2", "/orders/13", "Googlebot/2.1", "", "US", "", "", 404, 1},
		{now, "demo.public.invalid", "2001:db8::3", "/.env", "x", "", "RU", "secret", "country", 403, 1},
		{now, "api.lab", "198.51.100.1", "/v1", "okhttp/5", "<b>", "zz", "", "", 200, 0},
	}
	log := ""
	for _, x := range lines {
		log += x.String()
	}
	write(t, traffic.LogFile(o.App), []byte(log))
	get := func(path string) (d analytics) {
		t.Helper()
		code, b := o.GetJSON(path)
		if code != 200 || json.Unmarshal([]byte(b), &d) != nil || strings.Contains(b, "RAHASIA123") {
			t.Fatalf("%s: %d %s", path, code, b)
		}
		return d
	}
	d := get("/api/traffic?days=1")
	if d.Requests != 5 || d.Views != 2 || d.Visitors != 3 || d.Blocked != 1 || len(d.Series) != now.Hour()+1 || d.Before != nil {
		t.Fatalf("%+v", d)
	}
	if s := fmt.Sprint(d.Sites); s != "[{demo 4 2 3 1} {api 1 0 1 0}]" {
		t.Error(s)
	}
	for kind, want := range map[string]string{"from": "[{google.com 2}]", "country": "[{ID 1}]", "browser": "[{Chrome 1} {Safari 1}]", "system": "[{Linux 1} {iOS 1}]", "device": "[{desktop 1} {phone 1}]",
		"who": "[{human 3} {bot 2}]", "bot": "[{Googlebot 1} {OkHttp 1}]", "status": "[{200 4} {404 1}]"} {
		if got := fmt.Sprint(d.By[kind]); got != want {
			t.Errorf("%s: %s", kind, got)
		}
	}
	if s := fmt.Sprint(d.Pages); s != "[{/ 1 1} {/orders/* 2 1}]" {
		t.Error("only pages, without pictures and scripts: " + s)
	}
	if len(d.Recent) != 7 || d.Recent[0].Site != "api" || d.Recent[0].CC != "" || d.Recent[1].Rule != "country" || !d.Recent[2].Bot || d.Recent[3].Agent != "Safari · iOS" {
		t.Errorf("%+v", d.Recent)
	}
	one := get("/api/sites/demo/traffic?days=7")
	if one.Requests != 5 || len(one.Series) != 7 || len(one.Sites) != 0 || len(one.Recent) != 6 {
		t.Errorf("%+v", one)
	}
	for _, q := range []string{"2", "x", "-1", "1.5"} {
		if code, _ := o.GetJSON("/api/traffic?days=" + q); code != 400 {
			t.Errorf("days=%s: %d", q, code)
		}
	}
	for days, columns := range map[int]int{30: 30, 90: 13, 365: 12} {
		if d := get(fmt.Sprintf("/api/traffic?days=%d", days)); len(d.Series) != columns || d.Requests != 6 {
			t.Errorf("%d days: %d columns, %d requests", days, len(d.Series), d.Requests)
		}
	}
	if core.OperatorScope("GET", "/api/traffic") != "" || core.OperatorScope("GET", "/api/traffic/storage") != "" {
		t.Error("an operator may only see their own sites")
	}
}

func TestAPeriodIsComparedWithTheSameHoursBefore(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	now := o.App.Now()
	hour := now.Truncate(time.Hour)
	log := ""
	for _, x := range []struct {
		back time.Duration
		n    int
	}{{24 * time.Hour, 5}, {25 * time.Hour, 3}, {time.Hour, 6}, {0, 1}, {40 * time.Hour, 0}, {48 * time.Hour, 1}} {
		for range x.n {
			log += visit{hour.Add(-x.back), "demo.lab", "198.51.100.1", "/", chromeLinux, "", "", "", "", 200, 1}.String()
		}
	}
	write(t, traffic.LogFile(o.App), []byte(log))
	_, b := o.GetJSON("/api/traffic?days=1")
	var d analytics
	if err := json.Unmarshal([]byte(b), &d); err != nil || d.Before == nil {
		t.Fatal(b)
	}
	if d.Before.Requests != 3 || d.Before.RequestsNow != 6 || d.Requests != 7 {
		t.Errorf("the hour that is still running does not count: %+v, %d", *d.Before, d.Requests)
	}
}

func TestVisitsAreCountedOnceWhenTwoPagesAskAtTheSameTime(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	log := ""
	for i := range 3000 {
		log += visit{o.App.Now(), "demo.lab", fmt.Sprintf("198.51.100.%d", i%200), "/", chromeLinux, "", "", "", "", 200, 1}.String()
	}
	write(t, traffic.LogFile(o.App), []byte(log))
	var wg sync.WaitGroup
	for range 8 {
		wg.Go(func() { _ = traffic.Collect(o.App) })
	}
	wg.Wait()
	var n int64
	if err := o.App.Store.DB.QueryRow("SELECT SUM(req) FROM traffic").Scan(&n); err != nil || n != 3000 {
		t.Fatal(n, err)
	}
}

func TestVisitsAreDeletedFromTheNumbersAndFromTheLogs(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	now, f := o.App.Now(), traffic.LogFile(o.App)
	at := func(host string, d time.Duration) string {
		return visit{now.Add(-d), host, "198.51.100.1", "/", chromeLinux, "", "", "sqli", "log", 200, 1}.String()
	}
	common := func(d time.Duration) string {
		return "198.51.100.1 - - [" + now.Add(-d).Format("02/Jan/2006:15:04:05 -0700") + "] \"GET / HTTP/1.1\" 200 1 \"-\" \"x\"\n"
	}
	day := 24 * time.Hour
	demo, api := filepath.Join(o.App.LogDir, "demo.log"), filepath.Join(o.App.LogDir, "api.log")
	write(t, f, []byte(at("demo.lab", time.Hour)+at("api.lab", time.Hour)+at("demo.public.invalid", 0)))
	write(t, f+".20270101-031000.gz", packed(at("demo.lab", 3*day)+at("api.lab", 3*day)))
	write(t, f+".20270102-031000.gz", packed(at("demo.lab", 3*day)))
	write(t, demo, []byte(common(day)))
	write(t, api, []byte(common(20*day)+"\ttanpa tanggal\n"+common(day)))
	write(t, filepath.Join(filepath.Dir(o.App.LogDir), "access.log"), []byte(common(day)))
	count := func(site string) (n int64) {
		if err := o.App.Store.DB.QueryRow("SELECT (SELECT COUNT(*) FROM traffic WHERE site=?1)+(SELECT COUNT(*) FROM traffic_dim WHERE site=?1)+(SELECT COUNT(*) FROM waf_num WHERE site=?1)+(SELECT COUNT(*) FROM waf_hit WHERE site=?1)", site).Scan(&n); err != nil {
			t.Fatal(err)
		}
		return n
	}
	if err := traffic.Collect(o.App); err != nil {
		t.Fatal(err)
	}
	if code, _ := o.Post("/api/traffic/clear", `{"site":"demo"}`); code != 403 || count("demo") == 0 {
		t.Fatalf("without the password: %d", code)
	}
	o.Stepup()
	for _, b := range []string{`{}`, `{"site":"demo","all":true}`, `{"site":"../x"}`} {
		if code, _ := o.Post("/api/traffic/clear", b); code != 400 || count("demo") == 0 {
			t.Fatalf("%s: %d", b, code)
		}
	}
	before := count("api")
	code, body := o.Post("/api/traffic/clear", `{"site":"demo"}`)
	if code != 200 || !strings.Contains(body, `"sites":["api"]`) || count("demo") != 0 || count("api") != before || before == 0 {
		t.Fatalf("%d %s, demo %d, api %d of %d", code, body, count("demo"), count("api"), before)
	}
	if b, _ := os.ReadFile(f); string(b) != at("api.lab", time.Hour) {
		t.Errorf("the shared log: %s", b)
	}
	if s := unpacked(t, f+".20270101-031000.gz"); s != at("api.lab", 3*day) {
		t.Errorf("the rotated log: %s", s)
	}
	if b, _ := os.ReadFile(demo); len(b) != 0 {
		t.Errorf("its own log: %s", b)
	}
	if _, err := os.Stat(f + ".20270102-031000.gz"); !os.IsNotExist(err) {
		t.Error("a rotated log without a line stays behind")
	}
	h, _ := os.OpenFile(f, os.O_APPEND|os.O_WRONLY, 0)
	_, _ = h.WriteString(at("api.lab", 0))
	_ = h.Close()
	_ = traffic.Collect(o.App)
	var n int64
	if _ = o.App.Store.DB.QueryRow("SELECT SUM(req) FROM traffic WHERE site='api'").Scan(&n); n != 2 {
		t.Errorf("old lines are not counted again and new ones are: %d", n)
	}
	for _, b := range []string{`{"keep":8,"raw":7}`, `{"keep":7}`, `{"keep":7,"raw":0}`} {
		if code, _ := o.Post("/api/traffic/storage", b); code != 400 {
			t.Errorf("%s: %d", b, code)
		}
	}
	if code, body = o.Post("/api/traffic/storage", `{"keep":90,"raw":14}`); code != 200 || !strings.Contains(body, `"keep":90`) || !strings.Contains(body, `"raw":14`) {
		t.Fatalf("%d %s", code, body)
	}
	if b, _ := os.ReadFile(api); string(b) != common(day) {
		t.Errorf("older than 14 days, and the line without a date below it: %s", b)
	}
	if code, body = o.Post("/api/traffic/clear", `{"all":true}`); code != 200 || !strings.Contains(body, `"rows":0,"raw_bytes":0`) {
		t.Fatalf("%d %s", code, body)
	}
	if left, _ := filepath.Glob(f + ".*"); len(left) != 0 {
		t.Error(left)
	}
}

func TestOldDetailsGoAndNumbersStay(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	now := o.App.Now()
	write(t, traffic.LogFile(o.App), []byte(visit{now.AddDate(0, 0, -20), "demo.lab", "198.51.100.1", "/lama", chromeLinux, "", "", "sqli", "log", 200, 1}.String()))
	traffic.Tidy(o.App)
	has := func(table string) bool {
		var n int64
		_ = o.App.Store.DB.QueryRow("SELECT COUNT(*) FROM " + table).Scan(&n)
		return n > 0
	}
	if !has("traffic_ip") || !has("waf_hit") {
		t.Fatal("20 days old, kept for 30")
	}
	o.Stepup()
	if code, b := o.Post("/api/traffic/storage", `{"keep":7,"raw":7}`); code != 200 {
		t.Fatal(b)
	}
	for table, want := range map[string]bool{"traffic_ip": false, "traffic_page": false, "waf_hit": false, "traffic": true, "waf_num": true, "traffic_dim": true} {
		if has(table) != want {
			t.Errorf("%s: %v", table, !want)
		}
	}
	var paths int64
	if _ = o.App.Store.DB.QueryRow("SELECT COUNT(*) FROM traffic_dim WHERE kind=?", store.DimAttack).Scan(&paths); paths != 0 {
		t.Error("attacked pages are details")
	}
}

func TestTheListsSayWhatTheyRefused(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	now := o.App.Now()
	hit := func(host, ip, uri, ua, cc, v string) string {
		return visit{now, host, ip, uri, ua, "", cc, "", v, 403, 0}.String()
	}
	write(t, traffic.LogFile(o.App), []byte(hit("demo.lab", "198.51.100.1", "/%61dmin/x?a=1", chromeLinux, "", "path")+hit("api.lab", "198.51.100.2", "/dump.SQL", chromeLinux, "", "path")+
		hit("demo.lab", "198.51.100.3", "/", "ahrefsbot/7", "", "ua")+hit("demo.public.invalid", "198.51.100.4", "/", chromeLinux, "RU", "country")+hit("demo.lab", "203.0.113.5", "/", chromeLinux, "", "ip")))
	o.SetLab("#!/bin/sh\necho '" + `{"on":true,"rates":[2],"sites":[],"ips":[{"ip":"203.0.113.0/24","act":"deny","sites":["demo"]},{"ip":"203.0.113.5","act":"deny","sites":["api"]}],"blocks":[{"kind":"path","value":"/admin"},{"kind":"path","value":"/*.sql","sites":["demo"]},{"kind":"path","value":"/*.sql"},{"kind":"ua","value":"AhrefsBot"},{"kind":"country","act":"deny","value":"RU"},{"kind":"country","act":"only","value":"ID"}]}` + "'\n")
	code, body := o.GetJSON("/api/waf?days=1")
	var d struct {
		IPs, Blocks []struct {
			Stopped *int64
			Seen    bool
		}
		Series   []struct{ Stopped, Seen int64 }
		ByRule   []struct{ Name string } `json:"by_rule"`
		Paths    []struct{ Name string }
		Visitors []struct{ IP, Act, CC string }
	}
	if code != 200 || json.Unmarshal([]byte(body), &d) != nil {
		t.Fatalf("%d %s", code, body)
	}
	got := ""
	for _, x := range append(d.IPs, d.Blocks...) {
		if x.Stopped == nil {
			got += "- "
		} else {
			got += fmt.Sprint(*x.Stopped, " ")
		}
	}
	if got != "1 0 1 0 1 1 1 - " || d.IPs[1].Seen {
		t.Errorf("%s in %s", got, body)
	}
	if n := len(d.Series) - 1; d.Series[n].Stopped != 5 || len(d.ByRule) != 4 || len(d.Paths) != 3 {
		t.Errorf("%s", body)
	}
	for _, v := range d.Visitors {
		if v.IP == "203.0.113.5" && v.Act != "deny" || v.IP == "198.51.100.4" && v.CC != "RU" {
			t.Errorf("%+v", v)
		}
	}
}
