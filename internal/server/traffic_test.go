package server_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/traffic"
)

func logLine(t time.Time, host, ip, uri string, status int, rule, verdict, limit string) string {
	return fmt.Sprintf(`{"t":%d.250,"h":"%s","ip":"%s","m":"GET","u":"%s","s":%d,"b":1000,"d":0.500,"a":"Mozilla/5.0","r":"%s","v":"%s","l":"%s"}`+"\n", t.Unix(), host, ip, uri, status, rule, verdict, limit)
}

func TestTrafficIsCountedOnceAcrossRotationAndHalfLines(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	a := o.App
	f := traffic.LogFile(a)
	if err := os.MkdirAll(filepath.Dir(f), 0o755); err != nil {
		t.Fatal(err)
	}
	now := a.Now()
	secret := "/reset?token=RAHASIA123"
	half := logLine(now, "toko.lab", "198.51.100.3", "/setengah", 200, "", "", "PASSED")
	write := func(flag int, s string) {
		t.Helper()
		h, err := os.OpenFile(f, os.O_CREATE|os.O_WRONLY|flag, 0o644)
		if err != nil {
			t.Fatal(err)
		}
		_, _ = h.WriteString(s)
		_ = h.Close()
		if err := traffic.Collect(a); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(o.Home, "sites/toko.conf"), []byte("server {}"), 0o600); err != nil {
		t.Fatal(err)
	}
	write(os.O_APPEND, logLine(now, "toko.lab", "198.51.100.1", "/orders/12?x=1", 200, "", "", "PASSED")+
		logLine(now, "toko.public.invalid", "198.51.100.2", "/orders/977", 500, "", "", "PASSED")+
		logLine(now, "toko.lab", "203.0.113.5", secret, 403, "secret", "block", "")+
		logLine(now, "toko.lab", "203.0.113.5", "/", 429, "", "", "REJECTED")+
		logLine(now, "blog.lab", "203.0.113.5", "/.env", 404, "secret", "log", "PASSED")+
		logLine(now.AddDate(0, 0, -90), "toko.lab", "198.51.100.1", "/", 200, "", "", "")+
		"bukan json\n"+logLine(now, "../x", "198.51.100.1", "/", 200, "", "", "")+logLine(now, "toko.lab", "bukan ip", "/", 200, "", "", "")+half[:40])
	write(os.O_APPEND, half[40:])
	_ = traffic.Collect(a) // nothing new
	type site struct {
		On                                     bool
		Requests, Visitors, Bytes, E5, Blocked int64
		Plain                                  int64
		Avg                                    int64 `json:"avg_ms"`
		Series                                 []struct{ Req int64 }
		Pages, Failing                         []struct {
			Path string
			N    int64
		}
	}
	read := func(q string) site {
		t.Helper()
		var s site
		if code, b := o.GetJSON("/api/sites/toko/traffic" + q); code != 200 || json.Unmarshal([]byte(b), &s) != nil {
			t.Fatalf("%d %s", code, b)
		}
		return s
	}
	s := read("?days=1")
	if last := len(s.Series) - 1; !s.On || s.Requests != 3 || s.Visitors != 3 || s.Bytes != 3000 || s.E5 != 1 || s.Blocked != 2 || s.Avg != 500 || last != now.Hour() || s.Series[last].Req != 3 {
		t.Fatalf("%+v", s)
	}
	if s.Pages[0].Path != "/orders/*" || s.Pages[0].N != 2 || len(s.Failing) != 1 {
		t.Fatalf("pages with a number count as one: %+v", s.Pages)
	}
	write(os.O_TRUNC, logLine(now, "toko.lab", "198.51.100.1", "/baru", 200, "", "", "PASSED"))
	if s = read(""); s.Requests != 4 || len(s.Series) != 7 || s.Plain != 0 {
		t.Fatalf("a rotated log is read from its start: %+v", s)
	}
	// Counted by a version before the browsers and sources, on the day of the update: the page has to say so for "today" as well.
	if _, err := a.Store.DB.Exec("UPDATE traffic SET req=req+7 WHERE site='toko'"); err != nil {
		t.Fatal(err)
	}
	if s = read("?days=1"); s.Requests != 11 || s.Plain != 7 {
		t.Fatalf("%+v", s)
	}
	o.SetLab("#!/bin/sh\necho '{\"on\":true,\"rates\":[2],\"sites\":[],\"ips\":[]}'\n")
	code, body := o.GetJSON("/api/waf?days=7")
	if code != 200 || strings.Contains(body, "RAHASIA123") || !strings.Contains(body, `"by_rule":[{"name":"secret","stopped":1,"seen":1}`) || !strings.Contains(body, `"rule":"rate"`) {
		t.Fatalf("%d %s", code, body)
	}
}

func TestWAFChangesAreCheckedBeforeTheyReachTheCommand(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if code, _ := o.Post("/api/waf/ip", `{"action":"block","ip":"203.0.113.7"}`); code != 403 {
		t.Fatalf("without the password: %d", code)
	}
	o.Stepup()
	for _, c := range [][2]string{
		{"/api/waf/ip", `{"action":"block","ip":"203.0.113.7; deny all"}`}, {"/api/waf/ip", `{"action":"block","ip":"--help"}`}, {"/api/waf/ip", `{"action":"drop","ip":"203.0.113.7"}`},
		{"/api/waf/ip", `{"action":"block","ip":"100.64.0.0/10"}`}, {"/api/waf/ip", `{"action":"block","ip":"203.0.113.7","sites":["--mode"]}`}, {"/api/waf/ip", `{"action":"block","ip":"203.0.113.7","sites":["panel"]}`},
		{"/api/waf/rule", `{"action":"add","kind":"mac","value":"x"}`}, {"/api/waf/rule", `{"action":"x","kind":"ua","value":"abc"}`}, {"/api/waf/rule", `{"action":"add","kind":"ua","value":" "}`},
		{"/api/waf/rule", `{"action":"add","kind":"ua","value":"a\nb"}`}, {"/api/waf/rule", `{"action":"add","kind":"path","value":"/a","sites":["../x"]}`},
		{"/api/waf/rule", `{"action":"add","kind":"path","value":"admin"}`}, {"/api/waf/rule", `{"action":"add","kind":"path","value":"/a?b"}`}, {"/api/waf/rule", `{"action":"add","kind":"country","value":"IDN"}`}, {"/api/waf/rule", `{"action":"add","kind":"ua","value":"é-bot"}`},
		{"/api/sites/demo/waf", `{"mode":"x"}`}, {"/api/sites/demo/waf", `{"rate":3}`}, {"/api/sites/demo/waf", `{}`},
	} {
		if code, b := o.Post(c[0], c[1]); code != 400 {
			t.Errorf("%v: %d %s", c, code, b)
		}
	}
	if strings.Contains(o.Calls(), "[waf]") {
		t.Fatal(o.Calls())
	}
	o.Post("/api/waf/ip", `{"action":"block","ip":"203.0.113.0/24","note":"--x"}`)
	o.Post("/api/sites/demo/waf", `{"mode":"block","rate":0,"login":true}`)
	o.Post("/api/waf/ip", `{"action":"block","ip":"100.64.0.0/10","sites":["demo","api"]}`)
	o.Post("/api/waf/rule", `{"action":"add","kind":"ua","value":"--only","note":"--x"}`)
	o.Post("/api/waf/rule", `{"action":"add","kind":"country","value":"ID","only":true,"sites":["demo"]}`)
	for _, want := range []string{"[waf][ip][block][100.64.0.0/10][--site][demo][--site][api]", "[waf][rule][add][ua][--value=--only][--note=--x]",
		"[waf][rule][add][country][--value=ID][--site][demo][--only]", "[waf][ip][block][203.0.113.0/24][--note=--x]", "[waf][site][demo][--mode][block][--rate][0][--login][on]"} {
		if !strings.Contains(o.Calls(), want) {
			t.Errorf("%s missing in %s", want, o.Calls())
		}
	}
}
