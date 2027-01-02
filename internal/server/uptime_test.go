package server_test

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestUptimeIsReadLikeTheSiteItself(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	st := o.App.Store
	hour := o.Now().Unix() - o.Now().Unix()%3600
	if err := st.SaveUptime(map[store.SiteTime]store.Checks{{Site: "demo", T: hour}: {OK: 9, Fail: 1, MS: 90}, {Site: "api", T: hour}: {OK: 3, MS: 30}, {Site: "panel", T: hour}: {OK: 3}},
		[]store.Outage{{Site: "api", Start: hour, Last: hour + 60, Back: hour + 120, Code: 502}}); err != nil {
		t.Fatal(err)
	}
	type list struct {
		Sites []struct {
			Site    string
			Pct     float64
			Outages int
		}
	}
	read := func(want int) list {
		t.Helper()
		var l list
		if code, b := o.GetJSON("/api/uptime?days=1"); code != 200 || json.Unmarshal([]byte(b), &l) != nil || len(l.Sites) != want {
			t.Fatalf("%d %s", code, b)
		}
		return l
	}
	if l := read(3); l.Sites[0].Site != "api" || l.Sites[0].Pct != 100 || l.Sites[0].Outages != 1 || l.Sites[1].Pct != 90 {
		t.Errorf("%+v", l)
	}
	for q, want := range map[string]int{"": 200, "?days=1": 200, "?days=90": 200, "?days=365": 400, "?days=x": 400, "?days=-1": 400} {
		for _, p := range []string{"/api/sites/demo/uptime", "/api/uptime"} {
			if code, b := o.GetJSON(p + q); code != want {
				t.Errorf("%s%s: %d %s", p, q, code, b)
			}
		}
	}
	if code, _ := o.GetJSON("/api/sites/tidak-ada/uptime"); code != 404 {
		t.Error(code)
	}
	for _, p := range []string{"/api/uptime", "/api/sites/demo/uptime"} {
		if w := o.Do("GET", p, "", "", "", nil); w.Code != 401 {
			t.Errorf("%s without a session: %d", p, w.Code)
		}
	}
	o.Stepup()
	tok, _ := o.MkToken("read")
	if code, b := o.Bearer("GET", "/api/sites/demo/uptime", "", tok); code != 200 || !strings.Contains(b, `"pct":90`) {
		t.Errorf("a read token: %d %s", code, b)
	}

	admin := o.Cookie
	as := func(name, role string, sites ...string) {
		t.Helper()
		st.CreateAccount(name, "x", []byte("x"), store.RoleViewer, 1)
		if role == store.RoleOperator {
			o.Stepup()
			if code, b := o.Post("/api/accounts/"+name+"/role", `{"role":"`+manager+`","sites":["`+strings.Join(sites, `","`)+`"]}`); code != 200 {
				t.Fatalf("%d %s", code, b)
			}
		}
		if _, err := st.DB.Exec("UPDATE users SET must_change=0"); err != nil {
			t.Fatal(err)
		}
		o.Cookie, _ = st.NewSession(st.GetUser(name).ID, "full", o.Now())
	}
	as("budi", store.RoleOperator, "demo")
	if l := read(1); l.Sites[0].Site != "demo" {
		t.Errorf("an operator sees other sites: %+v", l)
	}
	for p, want := range map[string]int{"/api/sites/demo/uptime": 200, "/api/sites/api/uptime": 403, "/api/sites/panel/uptime": 403} {
		if code, _ := o.GetJSON(p); code != want {
			t.Errorf("operator %s: %d", p, code)
		}
	}
	o.Cookie = admin
	as("wati", store.RoleViewer)
	read(3)
	if code, _ := o.GetJSON("/api/sites/api/uptime"); code != 200 {
		t.Errorf("a viewer reads every site: %d", code)
	}
}

func TestUptimeGoesWithTheSite(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	st := o.App.Store
	if err := st.SaveUptime(map[store.SiteTime]store.Checks{{Site: "lama", T: o.Now().Unix()}: {OK: 1}}, nil); err != nil {
		t.Fatal(err)
	}
	o.Stepup()
	// Removed in the terminal before; the name is used again.
	if code, b := o.Post("/api/sites", `{"name":"lama","target":"`+o.Home+`/Developer/proj"}`); code != 200 {
		t.Fatalf("%d %s", code, b)
	}
	if st.UptimeSince("lama") != 0 {
		t.Error("a new site inherits the history of an old one")
	}
}

func TestWeeklySummaryNamesOutagesOnlyWhenThereWereAny(t *testing.T) {
	_, _, _, _, env := setupNotify(t, "bad")
	o := env.(interface {
		Now() time.Time
		GetJSON(string) (int, string)
	})
	st := testenv.AppOf(env).Store
	body := func() string {
		t.Helper()
		var v struct{ Body string }
		if c, b := o.GetJSON("/api/notify/weekly?preview=1"); c != 200 || json.Unmarshal([]byte(b), &v) != nil {
			t.Fatalf("%d %s", c, b)
		}
		return v.Body
	}
	now := o.Now().Unix()
	add := func(site string, ago, long int64) {
		t.Helper()
		if err := st.SaveUptime(nil, []store.Outage{{Site: site, Start: now - ago, Last: now - ago + long - 60, Back: now - ago + long}}); err != nil {
			t.Fatal(err)
		}
	}
	add("lama", 8*86400, 3600)
	if b := body(); strings.Contains(b, "gangguan") || !strings.Contains(b, "Tidak ada situs yang tercatat bermasalah.") {
		t.Errorf("a calm week: %s", b)
	}
	add("toko", 86400, 35*60)
	if b := body(); !strings.Contains(b, "1 gangguan situs: toko, 35 menit.") || strings.Contains(b, "Tidak ada situs") {
		t.Errorf("%s", b)
	}
	add("blog", 2*86400, 3*3600+600)
	if b := body(); !strings.Contains(b, "2 gangguan situs. Terlama: blog, 3 jam.") {
		t.Errorf("%s", b)
	}
	add("blog", 6*86400, 50*3600)
	if b := body(); !strings.Contains(b, "3 gangguan situs. Terlama: blog, 2 hari.") {
		t.Errorf("%s", b)
	}
}
