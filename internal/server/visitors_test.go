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

// The page has to show which address a visitor really has, and whether a blocked one ever met anybody.
func TestWAFShowsTheRealVisitorsAndWhatABlockDoes(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	f, now := traffic.LogFile(o.App), o.App.Now()
	if err := os.MkdirAll(filepath.Dir(f), 0o755); err != nil {
		t.Fatal(err)
	}
	v6 := "2001:db8:39f4:137d::1f1:1fb"
	log := strings.Repeat("x", 3<<20) + "\n" + // older lines beyond the part that is read
		logLine(now.Add(-25*time.Hour), "toko.lab", "198.51.100.77", "/", 200, "", "", "PASSED") +
		logLine(now.Add(-3*time.Minute), "toko.public.invalid", v6, "/", 200, "", "", "PASSED") +
		logLine(now.Add(-2*time.Minute), "blog.lab", v6, "/reset?token=RAHASIA123", 200, "", "", "PASSED") +
		logLine(now.Add(-time.Minute), "toko.lab", "203.0.113.5", "/", 403, "", "ip", "") +
		logLine(now, "toko.lab", "203.0.113.5", "/", 403, "", "ip", "") +
		logLine(now, "../x", "198.51.100.1", "/", 200, "", "", "") + "{\"t\":"
	if err := os.WriteFile(f, []byte(log), 0o600); err != nil {
		t.Fatal(err)
	}
	o.SetLab("#!/bin/sh\necho '" + `{"on":true,"rates":[2],"sites":[{"name":"toko","covered":false}],"ips":[{"ip":"203.0.113.0/24","act":"deny"},{"ip":"203.0.113.9","act":"allow"},{"ip":"104.28.213.128","act":"deny"},{"ip":"2001:db8::/32","act":"allow"},{"ip":"rusak"}]}` + "'\n")
	code, body := o.GetJSON("/api/waf?days=1")
	var d struct {
		Visitors []struct {
			IP, Act, UA string
			Sites       []string
			N, Last     int64
			CC          string
		}
		IPs []struct {
			IP            string
			Stopped, Last int64
			Seen          bool
		}
		Sites []struct{ Covered bool }
	}
	if code != 200 || json.Unmarshal([]byte(body), &d) != nil || strings.Contains(body, "RAHASIA123") {
		t.Fatalf("%d %s", code, body)
	}
	if got := fmt.Sprint(d.Visitors); got != fmt.Sprintf("[{203.0.113.5 deny Mozilla/5.0 [toko] 2 %d } {%s allow Mozilla/5.0 [blog toko] 2 %d }]", now.Unix(), v6, now.Add(-2*time.Minute).Unix()) {
		t.Errorf("visitors: %s", got)
	}
	if got := fmt.Sprint(d.IPs); got != fmt.Sprintf("[{203.0.113.0/24 2 %d true} {203.0.113.9 0 0 false} {104.28.213.128 0 0 false} {2001:db8::/32 0 0 true} {rusak 0 0 false}]", now.Unix()) {
		t.Errorf("list: %s", got)
	}
	o.SetLab("#!/bin/sh\necho '" + `{"on":true,"rates":[2],"sites":[],"ips":[],"blocks":[{"kind":"path","value":"/data%20lama/*.sql","act":"deny"},{"kind":"path","value":"/data lama","act":"deny"},{"kind":"path","value":"/data","act":"deny"}]}` + "'\n")
	if err := os.WriteFile(f, []byte(logLine(now, "toko.lab", "203.0.113.5", "/data%20lama/x/a.sql?b", 403, "", "path", "")), 0o600); err != nil {
		t.Fatal(err)
	}
	var b struct{ Blocks []struct{ Stopped int64 } }
	if code, body = o.GetJSON("/api/waf?days=1"); code != 200 || json.Unmarshal([]byte(body), &b) != nil || fmt.Sprint(b.Blocks) != "[{1} {1} {0}]" {
		t.Errorf("a page is compared the way nginx sees it: %d %+v", code, b.Blocks)
	}
	if len(d.Sites) != 1 || d.Sites[0].Covered {
		t.Errorf("%+v", d.Sites)
	}
}

// With its rules off a site is still logged and still goes by the block list; what looks like an attack is a visit there.
func TestASiteWithItsRulesOffIsCountedAndADamagedListIsReported(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	f, now := traffic.LogFile(o.App), o.App.Now()
	for _, x := range []string{filepath.Dir(f), filepath.Join(o.Home, "sites")} {
		if err := os.MkdirAll(x, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(o.Home, "sites/toko.conf"), []byte("server {}"), 0o600); err != nil {
		t.Fatal(err)
	}
	log := logLine(now, "toko.lab", "198.51.100.1", "/?id=1+union+select+1", 200, "sqli", "", "") + logLine(now, "toko.lab", "203.0.113.7", "/", 403, "", "ip", "")
	if err := os.WriteFile(f, []byte(log), 0o600); err != nil {
		t.Fatal(err)
	}
	const file = "/x/guard/guard.json.rusak-20261228-210000"
	o.SetLab("#!/bin/sh\necho '" + `{"on":true,"rates":[2],"sites":[{"name":"toko","mode":"off"}],"ips":[{"ip":"203.0.113.7","act":"deny","sites":[]}],"blocks":[],"damaged":"` + file + `"}` + "'\n")
	var w struct {
		Damaged  string
		Recent   []struct{ IP, Rule string }
		Visitors []struct{ IP, Act string }
	}
	code, body := o.GetJSON("/api/waf?days=1")
	if code != 200 || json.Unmarshal([]byte(body), &w) != nil || w.Damaged != file || fmt.Sprint(w.Recent) != "[{203.0.113.7 ip}]" || fmt.Sprint(w.Visitors) != "[{198.51.100.1 } {203.0.113.7 deny}]" {
		t.Errorf("%d %s", code, body)
	}
	var s struct{ Requests, Blocked int64 }
	if code, body = o.GetJSON("/api/sites/toko/traffic?days=1"); code != 200 || json.Unmarshal([]byte(body), &s) != nil || s.Requests != 1 || s.Blocked != 1 {
		t.Errorf("%d %s", code, body)
	}
}

// What the owner typed goes through the panel unchanged: masking the raw output ate the quote behind a note such as "token: x", and then the whole page was
// gone, with the entry that could not be removed on it.
func TestTheBlockListIsShownAsItWasTyped(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	long := strings.Repeat("a", 40)
	ips := []string{`{"ip":"203.0.113.7","act":"deny","sites":["` + long + `"],"note":"token: bocor"}`}
	for i := range 999 {
		ips = append(ips, fmt.Sprintf(`{"ip":"198.51.%d.%d","act":"deny","sites":[],"note":"%s"}`, i/250, i%250, strings.Repeat("catatan ", 10)))
	}
	list := `{"on":true,"rates":[2],"sites":[{"name":"` + long + `"}],"ips":[` + strings.Join(ips, ",") + `],"blocks":[{"kind":"path","value":"/key=1","act":"deny"},{"kind":"ua","value":"Bearer x","act":"deny"}]}`
	f := filepath.Join(t.TempDir(), "status.json")
	if err := os.WriteFile(f, []byte(list), 0o600); err != nil {
		t.Fatal(err)
	}
	o.SetLab("#!/bin/sh\ncat '" + f + "'\n")
	code, body := o.GetJSON("/api/waf?days=1")
	var d struct {
		Sites  []struct{ Name string }
		IPs    []struct{ Note string }
		Blocks []struct{ Value string }
	}
	if code != 200 || json.Unmarshal([]byte(body), &d) != nil || len(d.IPs) != 1000 {
		t.Fatalf("%d %.300s", code, body)
	}
	if got := fmt.Sprint(d.Sites, d.IPs[0], d.Blocks); got != "[{"+long+"}] {token: bocor} [{/key=1} {Bearer x}]" {
		t.Error(got)
	}
}

func TestABlockCanNameEverySite(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	sites := []string{}
	for i := range 200 {
		sites = append(sites, fmt.Sprintf(`"%s%03d"`, strings.Repeat("a", 37), i))
	}
	for path, in := range map[string]string{"/api/waf/ip": `{"action":"block","ip":"203.0.113.7","sites":[`, "/api/waf/rule": `{"action":"add","kind":"ua","value":"AhrefsBot","sites":[`} {
		if code, b := o.Post(path, in+strings.Join(sites, ",")+"]}"); code != 200 {
			t.Errorf("%s: %d %s", path, code, b)
		}
		if code, _ := o.Post(path, in+strings.Join(append(sites, `"toko"`), ",")+"]}"); code != 400 {
			t.Errorf("%s: 201 sites: %d", path, code)
		}
	}
}
