package server_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const pausedLab = `case "$1 $2" in
"deploy info") printf '{"site":"demo","dir":"/x","php":"8.4","steps":[],"git":null}';;
"deploy history") printf '{"runs":[]}';;
"laravel status") printf '{"site":"demo","steps":[]}';;
"laravel queue") printf '{"failed":[],"total":0,"waiting":0,"connection":"database","driver":"database","workers":[],"errors":[]}';;
"public attack") printf '{"down":0,"why":"","sites":[{"site":"demo","public":true,"on":false,"since":0,"until":0,"page":false,"free":["/api"],"asked":0,"passed":0}]}';;
"public check") printf '{"items":[{"id":"waf","level":"warn","detail":"log"}]}';;
"public status") printf '{"installed":true,"tunnels":[],"domain":{"domain":"","state":"off"}}';;
"public domain") printf '{"domain":"","state":"off"}';;
"site folder") printf '{"name":"demo","dir":"/x","size":1}';;
"preview list") printf '{"limits":{},"copies":[]}';;
"preview check") printf '{"ok":true,"why":""}';;
"preview branches") printf '{"default":"main","branches":[]}';;
"isolate status") printf '{"damaged":false,"sites":{"demo":{"state":"off","why":""}}}';;
"waf body") printf '{"running":true,"sites":[{"site":"demo","mode":"log","public":true}],"rows":[]}';;
"sys stats") printf '{"exists":true,"requests":3}';;
*) echo "ok $1 $2";; esac`

// Pausing a site renames <name>.conf to <name>.conf.disabled, as `macpanel site disable` does.
func pause(t *testing.T, a *core.App, name string) {
	t.Helper()
	if err := os.Rename(a.SiteFile(name), a.SiteFile(name)+".disabled"); err != nil {
		t.Fatal(err)
	}
}

// askProject: read routes that stay closed while a site is paused, and why. A new read route opens, or is put here.
var askProject = map[string]string{
	"deploy/history": "`macpanel deploy` refuses a paused site", "laravel": "runs artisan of the project", "queue": "runs artisan of the project",
	"previews/check": "a paused site gets no new copy", "previews/branches": "a paused site gets no new copy",
}

func siteRoutes(method string) (paths []string) {
	for _, rt := range server.Routes() {
		if rest, ok := strings.CutPrefix(rt.Path, "/api/sites/{name}/"); ok && rt.Method == method {
			paths = append(paths, rest)
		}
	}
	return paths
}

// fillSite gives the site demo of the test environment something to read.
func fillSite(t *testing.T, home string) {
	t.Helper()
	for path, text := range map[string]string{
		filepath.Join(home, "Developer/proj/.env"):                     "APP_NAME=Toko\n",
		filepath.Join(home, "Developer/proj/.env.example"):             "APP_NAME=\nAPP_KEY=\n",
		filepath.Join(home, "Developer/proj/artisan"):                  "x",
		filepath.Join(home, "Developer/proj/storage/logs/laravel.log"): "[2026-12-29 10:00:00] local.ERROR: rusak\n",
		filepath.Join(home, "logs/demo.log"):                           "203.0.113.7 - - [29/Dec/2026:10:00:00 +0700] \"GET / HTTP/1.1\" 200 5 \"-\" \"-\"\n",
		filepath.Join(home, "error.log"):                               "2026/12/29 10:00:00 [error] 1#1: *1 rusak, client: 203.0.113.7, server: demo.lab, request: \"GET / HTTP/1.1\"\n",
	} {
		_ = os.MkdirAll(filepath.Dir(path), 0o755)
		if err := os.WriteFile(path, []byte(text), 0o644); err != nil {
			t.Fatal(err)
		}
	}
}

// Every page about a site is readable while it is paused: that is when its log is needed most. The answer is the one of the active site.
func TestAPausedSiteCanStillBeRead(t *testing.T) {
	o := testenv.NewOpsEnv(t, pausedLab)
	fillSite(t, o.Home)
	o.Stepup()
	paths := siteRoutes("GET")
	if len(paths) < 18 {
		t.Fatalf("only %d routes found: %v", len(paths), paths)
	}
	paths = append(paths, "logs?kind=access", "logs?kind=error", "logs?kind=app", "logs?kind=php")
	read := func(name, p string) (int, string) {
		w := o.Do("GET", "/api/sites/"+name+"/"+p, "", o.Cookie, "", nil)
		return w.Code, w.Body.String()
	}
	active := map[string]string{}
	for _, p := range paths {
		code, body := read("demo", p)
		if code != 200 && p != "logs" { // without a kind the log is a 400
			t.Fatalf("%s of the active site: %d %s", p, code, body)
		}
		active[p] = strings.Replace(body, `"paused":false`, `"paused":true`, 1)
	}
	for p, want := range map[string]string{"logs?kind=access": "203.0.113.7", "logs?kind=error": "rusak", "logs?kind=app": "local.ERROR", "settings": `"laravel":true`, "env": "APP_NAME=Toko", "config": "fastcgi_pass"} {
		if !strings.Contains(active[p], want) {
			t.Fatalf("%s should hold %q, or this test compares nothing: %s", p, want, active[p])
		}
	}
	pause(t, o.App, "demo")
	for _, p := range paths {
		code, body := read("demo", p)
		if askProject[p] != "" {
			if code != 404 {
				t.Errorf("GET %s of a paused site: %d %s", p, code, body)
			}
		} else if body != active[p] {
			t.Errorf("GET %s of a paused site: %d %s\nactive: %s", p, code, body, active[p])
		}
	}
	if _, body := read("demo", "settings"); !strings.Contains(body, `"paused":true`) {
		t.Errorf("the page has to know that the site is paused: %s", body)
	}
	before := o.Calls()
	for _, p := range paths {
		if p == "folder" || p == "deploy" || p == "logs" { // the first two ask lab, which knows every site by itself
			continue
		}
		if code, body := read("karangan", p); code != 404 || !strings.Contains(body, "situs tidak ada") {
			t.Errorf("GET %s of a site that does not exist: %d %s", p, code, body)
		}
	}
	if o.Calls() != before {
		t.Error("lab was called for a site that does not exist")
	}
}

// What changes a site is refused while it is paused, as before. Listed: what has to work on a paused site.
func TestAPausedSiteCannotBeChanged(t *testing.T) {
	o := testenv.NewOpsEnv(t, pausedLab)
	fillSite(t, o.Home)
	o.Stepup()
	pause(t, o.App, "demo")
	may := map[string]bool{"{action}": true, "remove": true, "public/off": true, "deploy": true}
	before := o.Calls()
	for _, p := range siteRoutes("POST") {
		if may[p] || strings.HasPrefix(p, "preview/") { // the name in preview/... is that of a copy; a paused one can still be removed
			continue
		}
		body := map[string]string{"waf": `{"mode":"off"}`, "env": `{"content":"A=1"}`, "queue": `{"action":"retry"}`, "clone": `{"dst":"salinan"}`}[p]
		if body == "" {
			body = `{}`
		}
		if code, b := o.Post("/api/sites/demo/"+strings.ReplaceAll(p, "{user}", "budi"), body); code != 404 || !strings.Contains(b, "situs tidak ada") {
			t.Errorf("POST %s on a paused site: %d %s", p, code, b)
		}
	}
	if o.Calls() != before {
		t.Errorf("lab was called: %s", strings.TrimPrefix(o.Calls(), before))
	}
	if b, _ := os.ReadFile(filepath.Join(o.Home, "Developer/proj/.env")); string(b) != "APP_NAME=Toko\n" {
		t.Errorf(".env was changed: %s", b)
	}
}

// Pausing a site gives nobody more: an operator and a read-only account get the same yes and no as on an active site.
func TestPausingGivesNobodyMoreRights(t *testing.T) {
	o := testenv.NewOpsEnv(t, pausedLab)
	fillSite(t, o.Home)
	o.Stepup()
	conf, _ := os.ReadFile(o.App.SiteFile("demo"))
	if err := os.WriteFile(o.App.SiteFile("lain"), conf, 0o644); err != nil {
		t.Fatal(err)
	}
	st, admin, csrf := o.App.Store, o.Cookie, o.Csrf
	st.CreateAccount("budi", "x", []byte("x"), store.RoleViewer, 1)
	paths := append(siteRoutes("GET"), "logs?kind=access", "logs?kind=app", "logs?kind=php")
	for _, role := range []string{store.RoleViewer, store.RoleOperator} {
		if role == store.RoleOperator {
			o.Cookie, o.Csrf = admin, csrf
			if code, b := o.Post("/api/accounts/budi/role", `{"role":"`+manager+`","sites":["demo"]}`); code != 200 {
				t.Fatalf("%d %s", code, b)
			}
		}
		if _, err := st.DB.Exec("UPDATE users SET must_change=0"); err != nil {
			t.Fatal(err)
		}
		o.Cookie, _ = st.NewSession(st.GetUser("budi").ID, "full", o.Now())
		codes := func() map[string]int {
			got := map[string]int{}
			for _, site := range []string{"demo", "lain"} {
				for _, p := range paths {
					got[site+" "+p], _ = o.GetJSON("/api/sites/" + site + "/" + p)
				}
			}
			return got
		}
		active := codes()
		pause(t, o.App, "demo")
		pause(t, o.App, "lain")
		for k, code := range codes() {
			_, p, _ := strings.Cut(k, " ")
			if want := active[k]; code != want && (askProject[p] == "" || code != 404) {
				t.Errorf("%s, GET %s: %d while active, %d while paused", role, k, active[k], code)
			}
		}
		for _, p := range []string{"env", "env/keys", "hook", "queue", "logs?kind=app", "logs?kind=php"} {
			if role == store.RoleViewer && active["demo "+p] != 403 {
				t.Errorf("a read-only account, GET %s: %d", p, active["demo "+p])
			}
		}
		for _, p := range paths {
			if role == store.RoleOperator && active["lain "+p] != 403 {
				t.Errorf("an operator, GET %s of a site of somebody else: %d", p, active["lain "+p])
			}
		}
		for _, s := range []string{"demo", "lain"} {
			_ = os.Rename(o.App.SiteFile(s)+".disabled", o.App.SiteFile(s))
		}
	}
}
