package server_test

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Routes with a site or database in their path that stay with the admin, and why. A new one has to be put here or in operatorRoutes.
var adminOnlySite = map[string]string{
	"POST /api/sites/{name}/remove": "removes the site", "POST /api/sites/{name}/clone": "makes a new site", "GET /api/sites/{name}/public": "opens this Mac to the internet",
	"POST /api/sites/{name}/public/on": "opens this Mac to the internet", "POST /api/sites/{name}/public/off": "opens this Mac to the internet",
	"POST /api/sites/{name}/public/time": "opens this Mac to the internet", "POST /api/sites/{name}/public/fixed": "opens this Mac to the internet",
	"POST /api/sites/{name}/public/auth": "opens this Mac to the internet", "GET /api/sites/{name}/public/check": "opens this Mac to the internet",
	"POST /api/sites/{name}/waf/test": "belongs to the WAF page",
	"GET /api/sites/{name}/waf/body":  "belongs to the WAF page", "POST /api/sites/{name}/waf/body": "belongs to the WAF page",
	"GET /api/sites/{name}/attack": "belongs to opening a site", "POST /api/sites/{name}/attack": "belongs to opening a site", "POST /api/sites/{name}/attack/free": "belongs to opening a site",
	"POST /api/sites/{name}/waf/body/allow": "belongs to the WAF page", "POST /api/sites/{name}/waf/body/revoke": "belongs to the WAF page",
	"POST /api/sites/{name}/public/https": "opens this Mac to the internet", "POST /api/sites/{name}/preview/net": "lets a copy with real data and keys reach other services",
	"POST /api/sites/{name}/deploy/key": "the SSH keys of the Mac", "POST /api/sites/{name}/waf": "belongs to the WAF page", "POST /api/db/{engine}/{name}/drop": "removes the database",
	"GET /api/sites/{name}/isolate": "says which files of the owner the site asked for", "POST /api/sites/{name}/isolate/on": "belongs to opening a site", "POST /api/sites/{name}/isolate/off": "lets the site read the files of the owner",
	"POST /api/sites/{name}/isolate/allow": "lets the site read the files of the owner", "POST /api/sites/{name}/isolate/revoke": "belongs to opening a site",
	"GET /api/sites/{name}/queue": "runs the project to read its queue", "POST /api/sites/{name}/queue": "runs jobs of the project again",
}

func TestEveryRouteOfASiteIsDecidedForOperators(t *testing.T) {
	have := map[string]bool{}
	for _, rt := range server.Routes() {
		k := rt.Method + " " + rt.Path
		have[k] = true
		scope := core.OperatorScope(rt.Method, rt.Path)
		site, db := strings.HasPrefix(rt.Path, "/api/sites/{name}"), strings.HasPrefix(rt.Path, "/api/db/{engine}/{name}")
		if (site || db) && (scope == "") != (adminOnlySite[k] != "") {
			t.Errorf("%s: put it in operatorRoutes or in adminOnlySite", k)
		}
		if site && scope != "" && scope != "site" || db && scope != "" && scope != "db" {
			t.Errorf("%s: scope %q does not look at the name in the path", k, scope)
		}
	}
	for k := range adminOnlySite {
		if !have[k] {
			t.Errorf("%s no longer exists", k)
		}
	}
}

func TestOperatorReachesOnlyWhatWasAssigned(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	st := o.App.Store
	st.CreateAccount("budi", "x", []byte("x"), store.RoleViewer, 1)
	mine, other := st.AddJob("budi", "deploy demo", "ok", "punya budi", 0, o.Now()), st.AddJob("admin", "backup", "ok", "rahasia admin", 0, o.Now())
	admin, csrf := o.Cookie, o.Csrf
	o.Stepup()
	role := func(body string) int {
		o.Cookie, o.Csrf = admin, csrf
		code, _ := o.Post("/api/accounts/budi/role", body)
		return code
	}
	for _, bad := range []string{`{"role":"operator"}`, `{"role":"operator","sites":["panel"]}`, `{"role":"operator","sites":["tidak-ada"]}`, `{"role":"operator","sites":["../x"]}`,
		`{"role":"operator","sites":["demo"],"dbs":["pgsql/dev"]}`, `{"role":"operator","sites":["demo"],"dbs":["pgsql/tidakada"]}`, `{"role":"operator","sites":["demo"],"dbs":["proj"]}`, `{"role":"root"}`} {
		if code := role(bad); code != 400 {
			t.Errorf("%s: %d", bad, code)
		}
	}
	if code := role(`{"role":"operator","sites":["demo"],"dbs":["pgsql/proj"]}`); code != 200 {
		t.Fatal(code)
	}
	if _, b := o.GetJSON("/api/accounts"); !strings.Contains(b, `"access":{"sites":["demo"],"dbs":["pgsql/proj"]}`) {
		t.Fatal(b)
	}
	uid := st.GetUser("budi").ID
	if _, err := st.DB.Exec("UPDATE users SET must_change=0"); err != nil {
		t.Fatal(err)
	}
	tok, ss := st.NewSession(uid, "full", o.Now())
	o.Cookie, o.Csrf = tok, ss.CSRF
	want := map[string]int{
		"/api/me": 200, "/api/sites/demo/settings": 200, "/api/sites/demo/logs?kind=access": 200, "/api/sites/api/settings": 403, "/api/sites/api/logs?kind=access": 403, "/api/sites/api/env": 403,
		"/api/sites/panel/settings": 403, "/api/sites/demo/public": 403, "/api/db/pgsql/proj/dumps": 200, "/api/db/mysql/proj/dumps": 403, "/api/db/mysql/untung_demo/dumps": 403,
		"/api/system": 403, "/api/jobs": 403, "/api/audit": 403, "/api/accounts": 403, "/api/services": 403, "/api/waf": 403, "/api/backups": 403, "/api/redis/info": 403, "/api/alerts": 403,
		fmt.Sprint("/api/jobs/", mine): 200, fmt.Sprint("/api/jobs/", other): 404,
	}
	for p, code := range want {
		if got, b := o.GetJSON(p); got != code {
			t.Errorf("GET %s: %d, want %d: %.120s", p, got, code, b)
		}
	}
	var s struct{ Sites []struct{ Name string } }
	_, b := o.GetJSON("/api/sites")
	if json.Unmarshal([]byte(b), &s) != nil || len(s.Sites) != 1 || s.Sites[0].Name != "demo" {
		t.Errorf("sites: %s", b)
	}
	if _, b = o.GetJSON("/api/db"); strings.Contains(b, "untung_demo") || !strings.Contains(b, `"pgsql":["proj"]`) {
		t.Errorf("db: %s", b)
	}
	if _, b = o.GetJSON("/api/db/sizes"); strings.Contains(b, "untung_demo") || !strings.Contains(b, `"proj":123`) {
		t.Errorf("sizes: %s", b)
	}
	st.SetStepUp(st.GetSession(tok, o.Now(), 0).ID, o.Now().Add(time.Hour))
	before := o.Calls()
	for _, x := range [][2]string{{"/api/sites", `{"name":"baru"}`}, {"/api/sites/api/deploy", `{"steps":["git_pull"]}`}, {"/api/sites/demo/remove", `{"confirm":"demo"}`}, {"/api/sites/demo/public/on", `{}`},
		{"/api/accounts/budi/role", `{"role":"admin"}`}, {"/api/me/tokens", `{"name":"x","scope":"full","days":30}`}, {"/api/db/pgsql/proj/drop", `{"confirm":"proj"}`}, {"/api/tasks/job", `{}`}, {"/api/waf/ip", `{"action":"block","ip":"203.0.113.7"}`}} {
		if code, b := o.Post(x[0], x[1]); code != 403 {
			t.Errorf("POST %s: %d %s", x[0], code, b)
		}
	}
	if o.Calls() != before {
		t.Errorf("a refused request reached lab: %s", strings.TrimPrefix(o.Calls(), before))
	}
	if code, b := o.Post("/api/db/pgsql/proj/dump", `{}`); code != 200 {
		t.Errorf("dump of the own database: %d %s", code, b)
	}
	st.ForgetSiteAccess("demo") // the site was removed
	if code, _ := o.GetJSON("/api/sites/demo/settings"); code != 403 {
		t.Errorf("a new site with an old name: %d", code)
	}
	if code := role(`{"role":"viewer"}`); code != 200 || len(st.AccessOf(uid).DBs) != 0 {
		t.Errorf("another role keeps no access: %d", code)
	}
}
