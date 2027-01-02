package server_test

import (
	"net/http"
	"net/http/httptest"
	"os"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// What each right opens, written down a second time on purpose: a route that gets another right has to be changed here as well. {s} = /api/sites/{name},
// {d} = /api/db/{engine}/{name}. "" = every account with a role.
var rightOpens = map[store.Right]string{
	"": `POST /api/auth/logout, POST /api/auth/stepup, GET /api/me, GET /api/me/2fa, POST /api/me/2fa/setup, POST /api/me/2fa/enable, POST /api/me/2fa/disable, POST /api/me/lang,
		POST /api/me/profile, POST /api/me/password, GET /api/me/devices, POST /api/me/devices/revoke, GET /api/me/sessions, POST /api/me/sessions/revoke, POST /api/me/sessions/revoke-others,
		GET /api/security/logins, GET /api/security/new-logins, POST /api/security/new-logins/ack, GET /api/docs, GET /api/jobs/active, GET /api/jobs/{id}`,
	store.RightView: `GET /api/sites, GET /api/uptime, GET {s}/folder, GET {s}/settings, GET {s}/logs, GET {s}/stats, GET {s}/traffic, GET {s}/uptime`,
	store.RightConfig: `POST {s}/settings, GET {s}/config, POST {s}/config, POST {s}/restore, GET {s}/ssl, POST {s}/ssl/renew, GET {s}/pages, POST {s}/pages, POST {s}/maintenance,
		GET {s}/auth, POST {s}/auth/users, POST {s}/auth/users/{user}/remove, POST {s}/{action}, GET /api/php`,
	store.RightEnv:    `GET {s}/env, POST {s}/env, GET {s}/env/keys`,
	store.RightDeploy: `GET {s}/deploy, POST {s}/deploy, GET {s}/deploy/history, POST {s}/deploy/rollback, GET {s}/laravel, POST {s}/laravel`,
	store.RightCopies: `GET {s}/previews, POST {s}/previews, GET {s}/previews/check, GET {s}/previews/branches, POST {s}/previews/settings, POST {s}/preview/update, POST {s}/preview/refill,
		POST {s}/preview/keep, POST {s}/preview/remove`,
	store.RightHook:     `GET {s}/hook, POST {s}/hook, POST {s}/hook/remove`,
	store.RightQueue:    `GET {s}/queue, POST {s}/queue`,
	store.RightDBBackup: `GET /api/db, GET /api/db/sizes, POST {d}/dump, GET {d}/dumps, POST {d}/restore, POST {d}/upload`,
	store.RightDBUsers: `GET /api/db, GET /api/db/sizes, GET {d}/users, POST {d}/passwd, POST {d}/creds, GET {d}/dbusers, POST {d}/dbusers, POST {d}/dbusers/{user}/passwd,
		POST {d}/dbusers/{user}/privs, POST {d}/dbusers/{user}/remove`,
	store.RightLogins: "",
}

// needed: what a right cannot do without, here as well on purpose.
var needed = map[store.Right][]store.Right{
	store.RightDeploy: {store.RightView}, store.RightConfig: {store.RightView}, store.RightEnv: {store.RightView}, store.RightCopies: {store.RightView}, store.RightQueue: {store.RightView},
	store.RightHook: {store.RightView, store.RightDeploy},
}

// opens: the rights that open a route, by route.
func opens() map[string][]store.Right {
	out := map[string][]store.Right{}
	for right, list := range rightOpens {
		for _, k := range strings.Split(strings.NewReplacer("{s}", "/api/sites/{name}", "{d}", "/api/db/{engine}/{name}").Replace(list), ",") {
			if k = strings.TrimSpace(k); k != "" {
				out[k] = append(out[k], right)
			}
		}
	}
	return out
}

func mayReach(by []store.Right, picked []store.Right) bool {
	return slices.ContainsFunc(by, func(r store.Right) bool {
		return r == "" || slices.Contains(picked, r) && !slices.ContainsFunc(needed[r], func(n store.Right) bool { return !slices.Contains(picked, n) })
	})
}

// door sends requests to the real list of routes, with another handler behind each: it only writes down that the request came through.
type door struct {
	t      *testing.T
	mux    *http.ServeMux
	came   string
	cookie string
	csrf   string
}

func doorOf(t *testing.T, a *core.App, cookie, csrf string) *door {
	d := &door{t: t, mux: http.NewServeMux(), cookie: cookie, csrf: csrf}
	for _, rt := range server.Routes() {
		key := rt.Method + " " + rt.Path
		rt.H = func(_ *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
			d.came = key
			w.WriteHeader(299)
		}
		d.mux.HandleFunc(key, a.Wrap(rt))
	}
	return d
}

// through: whether a request for this route gets to its handler.
func (d *door) through(rt core.Route, path string) bool {
	d.t.Helper()
	r := httptest.NewRequest(rt.Method, path, strings.NewReader("{}"))
	r.RemoteAddr = "100.64.0.20:5555"
	r.Header.Set("Cookie", core.CookieName+"="+d.cookie)
	r.Header.Set("X-CSRF-Token", d.csrf)
	r.Header.Set("Origin", "https://panel.lab")
	if _, at := d.mux.Handler(r); at != rt.Method+" "+rt.Path {
		d.t.Fatalf("%s %s goes to %s", rt.Method, path, at)
	}
	w := httptest.NewRecorder()
	d.came = ""
	d.mux.ServeHTTP(w, r)
	if got := d.came != ""; got != (w.Code == 299) || !got && w.Code != 403 {
		d.t.Errorf("%s %s: %d %s", rt.Method, path, w.Code, w.Body)
	}
	return d.came != ""
}

// pathFor fills in a route for one site and one database; what is done to a copy is done to its own name.
func pathFor(rt core.Route, site, db string) string {
	p := strings.Replace(rt.Path, "/api/db/{engine}/{name}", "/api/db/"+db, 1)
	if strings.Contains(p, "{name}/preview/") && site == "demo" {
		site = loginCopy
	}
	return pathParamRE.ReplaceAllString(strings.Replace(p, "/api/sites/{name}", "/api/sites/"+site, 1), "x")
}

// withRights signs budi in with a role that has exactly these rights, for demo and pgsql/proj. The password was just entered.
func withRights(t *testing.T, a *core.App, rights ...store.Right) (cookie, csrf string) {
	t.Helper()
	st, now := a.Store, a.Now()
	if st.GetUser("budi") == nil {
		st.CreateAccount("budi", "x", []byte("x"), store.RoleViewer, 1)
	}
	id, err := st.AddRole("uji", "", rights, 1)
	if err != nil {
		if r, _ := st.Roles(); len(r) > 0 {
			id = r[len(r)-1].ID
		}
		if _, err = st.SaveRole(id, "uji", "", rights); err != nil {
			t.Fatal(err)
		}
	}
	if err := st.SetRoleAccess("budi", store.RoleRef{Kind: store.RoleOperator, ID: id}, store.Access{Sites: []string{"demo"}, DBs: []string{"pgsql/proj"}}); err != nil {
		t.Fatal(err)
	}
	return signedIn(t, a, "budi", now)
}

func signedIn(t *testing.T, a *core.App, name string, now time.Time) (cookie, csrf string) {
	t.Helper()
	if _, err := a.Store.DB.Exec("UPDATE users SET must_change=0"); err != nil {
		t.Fatal(err)
	}
	tok, ss := a.Store.NewSession(a.Store.GetUser(name).ID, "full", now)
	if got := a.Store.GetSession(tok, now, 0); got != nil {
		a.Store.SetStepUp(got.ID, now.Add(time.Hour))
	}
	return tok, ss.CSRF
}

func TestEveryRightOpensItsOwnRoutesAndNoOther(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	by, routes := opens(), server.Routes()
	for key := range by {
		if !slices.ContainsFunc(routes, func(rt core.Route) bool { return rt.Method+" "+rt.Path == key }) {
			t.Errorf("%s is no route", key)
		}
	}
	check := func(what string, picked []store.Right) {
		t.Helper()
		cookie, csrf := withRights(t, o.App, picked...)
		ss := o.App.Store.GetSession(cookie, o.Now(), 0)
		if ss == nil {
			t.Fatalf("%s: not signed in", what)
		}
		d := doorOf(t, o.App, cookie, csrf)
		before, open := o.Calls(), 0
		for _, rt := range routes {
			if rt.Level == core.Public || rt.Level == core.Pwd {
				continue
			}
			key, path := rt.Method+" "+rt.Path, pathFor(rt, "demo", "pgsql/proj")
			want := mayReach(by[key], ss.Rights)
			if got := d.through(rt, path); got != want {
				t.Errorf("%s: %s gets through %v, want %v", what, key, got, want)
			}
			if want {
				open++
				continue
			}
			if w := o.Do(rt.Method, path, "{}", cookie, csrf, nil); w.Code != 403 { // the real handler behind it
				t.Errorf("%s: %s %s: %d %s", what, rt.Method, path, w.Code, w.Body)
			}
		}
		o.App.BG.Wait()
		if got := ranSince(o, before); got != "" {
			t.Errorf("%s: a refused request ran %s", what, got)
		}
		t.Logf("%s: %d of %d routes", what, open, len(routes))
	}
	for _, r := range store.AllRights {
		check("only "+string(r), append([]store.Right{r}, needed[r]...))
		check("all but "+string(r), slices.DeleteFunc(slices.Clone(store.AllRights), func(x store.Right) bool { return x == r }))
	}
	check("all", store.AllRights)
}

// Such an account has no API tokens. One that is there anyway opens nothing, not even what needs no right.
func TestATokenOfAnAccountWithARoleOpensNothing(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	withRights(t, o.App, store.AllRights...)
	tok, _, _ := o.App.Store.AddToken(o.App.Store.GetUser("budi").ID, "lama", "full", 90, o.Now())
	for _, rt := range server.Routes() {
		if rt.Level == core.Public || rt.Level == core.Pwd {
			continue
		}
		if c, b := o.Bearer(rt.Method, pathFor(rt, "demo", "pgsql/proj"), "{}", tok); c != 403 && c != 401 { // 401: for a browser only
			t.Errorf("%s %s: %d %s", rt.Method, rt.Path, c, b)
		}
	}
}

// A right is for the sites and databases that were chosen for the account, and never for the panel itself.
func TestNoRightReachesASiteOrDatabaseThatWasNotChosen(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.SetCopies(strings.Replace(testenv.PreviewRecord, `"copies":{`, `"copies":{"api-main":{"parent":"api","branch":"main","data":"copy","state":"ok"},`, 1))
	cookie, csrf := withRights(t, o.App, store.AllRights...)
	uid := o.App.Store.GetUser("budi").ID
	if _, err := o.App.Store.DB.Exec("INSERT INTO operator_access(user_id,kind,name) VALUES(?,'site','panel'),(?,'site','api-main')", uid, uid); err != nil { // neither can be chosen
		t.Fatal(err)
	}
	d, before, n := doorOf(t, o.App, cookie, csrf), o.Calls(), 0
	for _, rt := range server.Routes() {
		if !strings.HasPrefix(rt.Path, "/api/sites/{name}") && !strings.HasPrefix(rt.Path, "/api/db/{engine}/{name}") {
			continue
		}
		n++
		for _, x := range [][2]string{{"api", "mysql/proj"}, {"panel", "pgsql/dev"}, {"api-main", "pgsql/lain"}, {"Demo", "pgsql/PROJ"}} {
			path := pathFor(rt, x[0], x[1])
			if d.through(rt, path) {
				t.Errorf("%s %s gets through", rt.Method, path)
			}
			if w := o.Do(rt.Method, path, "{}", cookie, csrf, nil); w.Code != 403 {
				t.Errorf("%s %s: %d %s", rt.Method, path, w.Code, w.Body)
			}
		}
	}
	o.App.BG.Wait()
	if got := ranSince(o, before); got != "" || n < 60 {
		t.Errorf("%d routes, ran %s", n, got)
	}
}

// testdata/operator-1.17.1.txt is the list of that version, taken from its code.
func TestOldOperatorsKeepExactlyWhatTheyCouldDo(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	raw, err := os.ReadFile("testdata/operator-1.17.1.txt")
	if err != nil {
		t.Fatal(err)
	}
	was := map[string]string{} // route -> scope
	for _, l := range strings.Split(strings.TrimSpace(string(raw)), "\n") {
		scope, key, _ := strings.Cut(l, " ")
		was[key] = scope
	}
	if len(was) != 78 {
		t.Fatalf("%d routes", len(was))
	}
	st := o.App.Store
	st.CreateAccount("budi", "x", []byte("x"), store.RoleOperator, 1) // as 1.17.1 stores it
	uid := st.GetUser("budi").ID
	if _, err := st.DB.Exec("INSERT INTO operator_access(user_id,kind,name) VALUES(?,'site','demo'),(?,'db','pgsql/proj')", uid, uid); err != nil {
		t.Fatal(err)
	}
	cookie, csrf := signedIn(t, o.App, "budi", o.Now())
	if st.GetSession(cookie, o.Now(), 0) != nil {
		t.Fatal("signed in without a role")
	}
	again, err := store.OpenStore(o.Dbp) // the update: the new panel starts
	if err != nil {
		t.Fatal(err)
	}
	again.DB.Close()
	ss := st.GetSession(cookie, o.Now(), 0)
	if ss == nil || ss.Role != store.RoleOperator || ss.RoleSeed != store.SeedManager {
		t.Fatalf("the session did not go on: %+v", ss)
	}
	d := doorOf(t, o.App, cookie, csrf)
	for _, rt := range server.Routes() {
		if rt.Level == core.Public || rt.Level == core.Pwd {
			continue
		}
		key := rt.Method + " " + rt.Path
		if got, could := d.through(rt, pathFor(rt, "demo", "pgsql/proj")), was[key] != ""; got != could {
			t.Errorf("%s: now %v, in 1.17.1 %v", key, got, could)
		}
		if got := d.through(rt, pathFor(rt, "api", "pgsql/lain")); got != (was[key] == "own") {
			t.Errorf("%s, of somebody else: now %v, in 1.17.1 %v", key, got, was[key] == "own")
		}
		if scope := core.OperatorScope(rt.Method, rt.Path); was[key] != "" && scope != was[key] {
			t.Errorf("%s: %q, in 1.17.1 %q", key, scope, was[key])
		}
		delete(was, key)
	}
	for key := range was {
		t.Errorf("%s is gone", key)
	}
	// What is not decided by the list of routes: jobs, the databases that lab is told, copies, and the sign-ins of others.
	push := &store.JobRow{User: "webhook", Action: "webhook_preview " + loginCopy + " abc"}
	ss.Access.Sites = append(ss.Access.Sites, loginCopy) // as Wrap does (copyAccess)
	if !core.SeesJob(ss, push) || core.SeesJob(ss, &store.JobRow{User: "admin", Action: "deploy demo"}) || !core.SeesSite(ss, "demo") || !core.SeesDB(ss, "pgsql", "proj") ||
		core.SeesAllLogins(ss) || strings.Join(core.OnlyDBs(ss, "x"), " ") != "x --only-db pgsql/proj" {
		t.Errorf("%+v", ss)
	}
}

// An admin and a read-only account are not held to rights at all.
func TestAdminAndReadOnlyReachWhatTheyDid(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.Stepup()
	d := doorOf(t, o.App, o.Cookie, o.Csrf)
	for _, rt := range server.Routes() {
		if rt.Level != core.Public && rt.Level != core.Pwd && !d.through(rt, pathFor(rt, "api", "mysql/lain")) {
			t.Errorf("an admin does not reach %s %s", rt.Method, rt.Path)
		}
	}
	o.App.Store.CreateAccount("siti", "x", []byte("x"), store.RoleViewer, 1)
	cookie, csrf := signedIn(t, o.App, "siti", o.Now())
	d = doorOf(t, o.App, cookie, csrf)
	for _, rt := range server.Routes() {
		if rt.Level != core.Public && rt.Level != core.Pwd && d.through(rt, pathFor(rt, "api", "mysql/lain")) != (rt.Method == "GET" || viewerMay[rt.Path]) {
			t.Errorf("a read-only account: %s %s", rt.Method, rt.Path)
		}
	}
}

// What stays stored for an account when its role loses a right counts for nothing.
func TestAChoiceWithoutTheRightCountsForNothing(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	cookie, csrf := withRights(t, o.App, store.RightView, store.RightDeploy, store.RightConfig)
	if ac := o.App.Store.AccessOf(o.App.Store.GetUser("budi").ID); len(ac.DBs) != 1 {
		t.Fatal("no database is stored, so this shows nothing")
	}
	o.Cookie, o.Csrf = cookie, csrf
	before := o.Calls()
	if c, b := o.Post("/api/sites/demo/deploy", `{"steps":["git_pull","artisan_migrate"]}`); c != 202 {
		t.Fatal(c, b)
	}
	o.App.BG.Wait()
	if got := strings.TrimSpace(ranSince(o, before)); got != "[deploy][run][demo][git_pull,artisan_migrate][--only-db][]" {
		t.Errorf("without a right for databases, lab was told %s", got)
	}
	// Without the right to copies: not in the list, and closed, also for what the other rights would open.
	if _, b := o.GetJSON("/api/sites"); !strings.Contains(b, `"name":"demo"`) || strings.Contains(b, loginCopy) {
		t.Errorf("sites: %s", b)
	}
	push := o.App.Store.AddJob("webhook", "webhook_preview "+loginCopy+" abcdef1", "gagal", "keluaran push", 1, o.Now())
	jobPath := "/api/jobs/" + testenv.Itoa(push)
	for p, want := range map[string]int{"/api/sites/demo/settings": 200, "/api/sites/" + loginCopy + "/settings": 403, "/api/sites/" + loginCopy + "/config": 403, jobPath: 404} {
		if c, b := o.GetJSON(p); c != want {
			t.Errorf("%s: %d, want %d: %s", p, c, want, b)
		}
	}
	o.Cookie, o.Csrf = withRights(t, o.App, store.RightView, store.RightCopies)
	if _, b := o.GetJSON("/api/sites"); !strings.Contains(b, loginCopy) {
		t.Errorf("with the right to copies: %s", b)
	}
	for p, want := range map[string]int{"/api/sites/" + loginCopy + "/settings": 200, "/api/sites/" + loginCopy + "/config": 403, jobPath: 200} {
		if c, b := o.GetJSON(p); c != want {
			t.Errorf("%s: %d, want %d: %s", p, c, want, b)
		}
	}
}
