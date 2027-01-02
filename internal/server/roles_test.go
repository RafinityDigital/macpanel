package server_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

type roleView struct {
	ID, Seed, Name, Desc string
	On, Fixed            bool
	Rights               []string
	Users                []struct {
		Name    string
		Display string `json:"display_name"`
	}
}

type asker interface {
	GetJSON(path string) (int, string)
	Post(path, body string) (int, string)
}

func rolesOf(t *testing.T, o asker) map[string]roleView {
	t.Helper()
	c, b := o.GetJSON("/api/roles")
	var d struct{ Roles []roleView }
	if c != 200 || json.Unmarshal([]byte(b), &d) != nil || len(d.Roles) < 2 || d.Roles[0].ID != "admin" || d.Roles[1].ID != "viewer" {
		t.Fatal(c, b)
	}
	out := map[string]roleView{}
	for _, r := range d.Roles {
		out[r.ID] = r
	}
	return out
}

// newRole makes a role and gives its id.
func newRole(t *testing.T, o asker, name string, rights ...string) string {
	t.Helper()
	c, b := o.Post("/api/roles", `{"name":`+testenv.JsonQuote(name)+`,"desc":"","rights":`+jsonOf(rights)+`}`)
	var d struct{ ID string }
	if c != 200 || json.Unmarshal([]byte(b), &d) != nil || !strings.HasPrefix(d.ID, "r") {
		t.Fatal(name, c, b)
	}
	return d.ID
}

func TestRolesAreMadeChangedAndDeleted(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	all := rolesOf(t, o)
	if len(all) != 4 || !all["admin"].Fixed || len(all["admin"].Users) != 1 || len(all["admin"].Rights) != len(store.AllRights) || !slices.Equal(all["viewer"].Rights, []string{"view"}) ||
		all["r1"].Seed != "manager" || all["r2"].Seed != "deploy" || all["r1"].Name != "" || all["r1"].Fixed || !all["r1"].On {
		t.Fatalf("%+v", all)
	}
	c, b := o.Post("/api/roles", `{"name":"  Tim   Frontend ","desc":" Kirim kode. ","rights":["hook","deploy","view","queue"]}`)
	if c != 200 || strings.TrimSpace(b) != `{"id":"r3"}` {
		t.Fatal(c, b)
	}
	if r := rolesOf(t, o)["r3"]; r.Name != "Tim Frontend" || r.Desc != "Kirim kode." || strings.Join(r.Rights, " ") != "view deploy hook queue" || !r.On || r.Users == nil {
		t.Errorf("%+v", r)
	}
	// What needs another right is not stored without it.
	if c, b := o.Post("/api/roles/r3", `{"name":"Tim Frontend","desc":"","rights":["hook","view","logins"]}`); c != 200 {
		t.Fatal(c, b)
	}
	if r := rolesOf(t, o)["r3"]; strings.Join(r.Rights, " ") != "view logins" || r.Desc != "" {
		t.Errorf("%+v", r)
	}
	// An example keeps its words in both languages until it gets a name.
	if c, b := o.Post("/api/roles/r2", `{"name":"","desc":"","rights":["view","deploy","env"]}`); c != 200 {
		t.Error(c, b)
	}
	for _, act := range []string{"disable", "enable"} {
		if c, b := o.Post("/api/roles/r2/"+act, `{}`); c != 200 || rolesOf(t, o)["r2"].On != (act == "enable") {
			t.Errorf("%s: %d %s", act, c, b)
		}
	}
	if c, b := o.Post("/api/roles/r2/remove", `{"confirm":"Pengelola"}`); c != 400 || !strings.Contains(b, "err.roles.confirm") {
		t.Errorf("another name: %d %s", c, b)
	}
	for id, name := range map[string]string{"r1": "Manager", "r2": "Deploy", "r3": "Tim Frontend"} { // an example: as it is shown in either language
		if c, b := o.Post("/api/roles/"+id+"/remove", `{"confirm":"`+name+`"}`); c != 200 {
			t.Errorf("%s: %d %s", id, c, b)
		}
	}
	if all := rolesOf(t, o); len(all) != 2 {
		t.Errorf("%+v", all)
	}
	_, audit := o.GetJSON("/api/audit?limit=200")
	for _, want := range []string{"Tim Frontend (view, deploy, hook, queue)", "Tim Frontend (view, logins) (sesi akunnya dicabut)", `"role_disable"`, `"role_enable"`, `"role_remove"`} {
		if !strings.Contains(audit, want) {
			t.Errorf("Activity does not say %s", want)
		}
	}
}

func TestARoleThatMakesNoSenseIsRefused(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	newRole(t, o, "Frontend", "view")
	for body, want := range map[string]string{
		`{"name":"x"}`:                                                             "400 err.roles.no_right",
		`{"name":"x","rights":[]}`:                                                 "400 err.roles.no_right",
		`{"name":"x","rights":["deploy","hook"]}`:                                  "400 err.roles.no_right",
		`{"name":"x","rights":["view","root"]}`:                                    "400 err.roles.unknown_right",
		`{"name":"x","rights":["View"]}`:                                           "400 err.roles.unknown_right",
		`{"name":"","rights":["view"]}`:                                            "400 err.roles.name_length",
		`{"name":"   ","rights":["view"]}`:                                         "400 err.roles.name_length",
		`{"name":"a\nb","rights":["view"]}`:                                        "400 err.roles.control",
		`{"name":"Front\u200bend","rights":["view"]}`:                              "400 err.roles.control",
		`{"name":"x","desc":"a\u0000","rights":["view"]}`:                          "400 err.roles.control",
		`{"name":"` + strings.Repeat("é", 33) + `","rights":["view"]}`:             "400 err.roles.name_length",
		`{"name":"x","desc":"` + strings.Repeat("é", 201) + `","rights":["view"]}`: "400 err.roles.desc_length",
		`{"name":"front  END"}`:                                                    "400 err.roles.no_right",
		`{"name":"front END","rights":["view"]}`:                                   "200",
		`{"name":"FRONTEND","rights":["view"]}`:                                    "409 err.roles.name_taken",
		`{"name":"admin","rights":["view"]}`:                                       "409 err.roles.name_taken",
		`{"name":"Hanya-Baca","rights":["view"]}`:                                  "409 err.roles.name_taken",
		`{"name":"read-only","rights":["view"]}`:                                   "409 err.roles.name_taken",
		`{"name":"Operator","rights":["view"]}`:                                    "409 err.roles.name_taken",
		`{"name":"manager","rights":["view"]}`:                                     "409 err.roles.name_taken",
		`{"name":"PENGELOLA","rights":["view"]}`:                                   "409 err.roles.name_taken",
		`{"name":"` + strings.Repeat("é", 32) + `","desc":"` + strings.Repeat("é", 200) + `","rights":["view"]}`: "200",
	} {
		c, b := o.Post("/api/roles", body)
		var d struct{ Code string }
		_ = json.Unmarshal([]byte(b), &d)
		if got := strings.TrimSpace(fmt.Sprint(c, " ", d.Code)); got != want {
			t.Errorf("%.80s: %s, want %s", body, got, want)
		}
	}
	for _, x := range [][2]string{{"admin", "400"}, {"viewer", "400"}, {"r99", "404"}, {"r0", "404"}, {"1", "404"}, {"operator", "404"}, {"r01", "404"}} {
		for _, act := range []string{"", "/enable", "/disable", "/remove"} {
			if c, b := o.Post("/api/roles/"+x[0]+act, `{}`); fmt.Sprint(c) != x[1] {
				t.Errorf("%s%s: %d %s", x[0], act, c, b)
			}
		}
	}
}

// Roles say who may do what, so they are for an admin in the browser.
func TestRolesAreForAnAdminInTheBrowser(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	writes := map[string]string{"/api/roles": `{"name":"Baru","rights":["view"]}`, "/api/roles/r2": `{"name":"Baru","rights":["view"]}`, "/api/roles/r2/disable": `{}`, "/api/roles/r2/enable": `{}`,
		"/api/roles/r2/remove": `{"confirm":"Deploy"}`}
	before := jsonOf(rolesOf(t, o))
	for p, body := range writes {
		if c, b := o.Post(p, body); c != 403 || !strings.Contains(b, "kata sandi ulang") {
			t.Errorf("without the password, %s: %d %s", p, c, b)
		}
	}
	o.Stepup()
	full, _ := o.MkToken("full")
	everything, _ := withRights(t, o.App, store.AllRights...)
	o.App.Store.CreateAccount("siti", "x", []byte("x"), store.RoleViewer, 1)
	viewer, viewerCsrf := signedIn(t, o.App, "siti", o.Now())
	everyCsrf := o.App.Store.GetSession(everything, o.Now(), 0).CSRF
	before = jsonOf(rolesOf(t, o))
	for p, body := range writes {
		if c, b := o.Bearer("POST", p, body, full); c != 403 {
			t.Errorf("a full token, %s: %d %s", p, c, b)
		}
		if c, b := o.As(everything, everyCsrf, "POST", p, body); c != 403 {
			t.Errorf("a role with every right, %s: %d %s", p, c, b)
		}
		if c, b := o.As(viewer, viewerCsrf, "POST", p, body); c != 403 {
			t.Errorf("a read-only account, %s: %d %s", p, c, b)
		}
	}
	for who, c := range map[string]func() (int, string){
		"a full token":            func() (int, string) { return o.Bearer("GET", "/api/roles", "", full) },
		"a role with every right": func() (int, string) { return o.As(everything, "", "GET", "/api/roles", "") },
		"a read-only account":     func() (int, string) { return o.As(viewer, "", "GET", "/api/roles", "") },
	} {
		if code, b := c(); code != 403 || strings.Contains(b, "rights") {
			t.Errorf("%s reads the roles: %d %s", who, code, b)
		}
	}
	if after := jsonOf(rolesOf(t, o)); after != before {
		t.Errorf("something was changed:\n%s\n%s", before, after)
	}
}

func TestARoleInUseIsNotDeleted(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	id := newRole(t, o, "Magang", "view")
	if c, b := o.Post("/api/accounts", `{"name":"rani","display_name":"Rani","role":"`+id+`","sites":["demo"]}`); c != 200 {
		t.Fatal(c, b)
	}
	if r := rolesOf(t, o)[id]; len(r.Users) != 1 || r.Users[0].Name != "rani" || r.Users[0].Display != "Rani" {
		t.Errorf("%+v", r)
	}
	if c, b := o.Post("/api/roles/"+id+"/remove", `{"confirm":"Magang"}`); c != 409 || !strings.Contains(b, "err.roles.used") {
		t.Errorf("%d %s", c, b)
	}
	if c, b := o.Post("/api/accounts/rani/role", `{"role":"viewer"}`); c != 200 {
		t.Fatal(c, b)
	}
	if c, b := o.Post("/api/roles/"+id+"/remove", `{"confirm":"Magang"}`); c != 200 {
		t.Errorf("%d %s", c, b)
	}
}

// Two requests at the same moment: one deletes the role, the other gives it to an account. Exactly one of them gets what it wants.
func TestGivingAndDeletingARoleAtTheSameMoment(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	o.App.Store.CreateAccount("rani", "x", []byte("x"), store.RoleViewer, 1)
	for i := range 25 {
		id := newRole(t, o, fmt.Sprint("Peran ", i), "view")
		var give, remove int
		var wg sync.WaitGroup
		wg.Add(2)
		go func() {
			defer wg.Done()
			give, _ = o.Post("/api/accounts/rani/role", `{"role":"`+id+`","sites":["demo"]}`)
		}()
		go func() {
			defer wg.Done()
			remove, _ = o.Post("/api/roles/"+id+"/remove", `{"confirm":"`+fmt.Sprint("Peran ", i)+`"}`)
		}()
		wg.Wait()
		_, there := rolesOf(t, o)[id]
		if given := give == 200; given == (remove == 200) || given != there || !given && give != 400 && give != 409 || given && remove != 409 {
			t.Fatalf("round %d: give %d, delete %d, role there %v", i, give, remove, there)
		}
		if c, b := o.Post("/api/accounts/rani/role", `{"role":"viewer"}`); c != 200 {
			t.Fatal(c, b)
		}
	}
}

func TestAnAccountGetsOnlyWhatItsRoleCanUse(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	sites, dbs, logins, both, off := newRole(t, o, "Situs", "view"), newRole(t, o, "Data", "dbBackup"), newRole(t, o, "Login", "logins"), newRole(t, o, "Semua", "view", "dbUsers"), newRole(t, o, "Mati", "view")
	if c, b := o.Post("/api/roles/"+off+"/disable", `{}`); c != 200 {
		t.Fatal(c, b)
	}
	n := 0
	for _, x := range []struct{ role, more, want string }{
		{sites, `"sites":["demo"]`, "200"},
		{sites, `"sites":[]`, "400 err.accounts.pick_access"},
		{sites, `"sites":["demo"],"dbs":["pgsql/proj"]`, "400 err.accounts.role_dbs"},
		{dbs, `"dbs":["pgsql/proj"]`, "200"},
		{dbs, `"dbs":[]`, "400 err.accounts.pick_access"},
		{dbs, `"dbs":["pgsql/dev"]`, "400 err.accounts.pick_db"},
		{dbs, `"sites":["demo"],"dbs":["pgsql/proj"]`, "400 err.accounts.role_sites"},
		{logins, `"sites":[],"dbs":[]`, "200"},
		{logins, `"sites":["demo"]`, "400 err.accounts.role_sites"},
		{both, `"sites":["demo"],"dbs":["pgsql/proj"]`, "200"},
		{both, `"dbs":["pgsql/proj"]`, "200"},
		{both, `"sites":["demo"]`, "200"},
		{both, `"sites":[]`, "400 err.accounts.pick_access"},
		{both, `"sites":["panel"]`, "400 err.accounts.pick_site"},
		{off, `"sites":["demo"]`, "409 err.roles.off"},
		{"r99", `"sites":["demo"]`, "400 err.roles.not_found"},
		{"operator", `"sites":["demo"]`, "400 err.roles.not_found"},
		{"", `"sites":["demo"]`, "200"}, // read-only, as before; what was picked does not count
	} {
		for _, path := range []string{"/api/accounts", "/api/accounts/lama/role"} {
			n++
			name, body := fmt.Sprint("akun-", n), `"role":"`+x.role+`",`+x.more+`}`
			if path == "/api/accounts" {
				body = `{"name":"` + name + `",` + body
			} else if body = "{" + body; x.role == "" {
				continue
			} else if name = "lama"; o.App.Store.GetUser(name) == nil {
				o.App.Store.CreateAccount(name, "x", []byte("x"), store.RoleViewer, 1)
			}
			c, b := o.Post(path, body)
			var d struct{ Code string }
			_ = json.Unmarshal([]byte(b), &d)
			if got := strings.TrimSpace(fmt.Sprint(c, " ", d.Code)); got != x.want {
				t.Errorf("%s %s: %s, want %s", path, body, got, x.want)
			}
			if made := o.App.Store.GetUser(name) != nil; path == "/api/accounts" && made != (c == 200) {
				t.Errorf("%s: %d, and the account is there: %v", body, c, made)
			}
		}
	}
	_, b := o.GetJSON("/api/accounts")
	for _, want := range []string{`"role":"` + sites + `","role_name":"Situs","role_seed":"","role_on":true`, `"role":"admin","role_name":"","role_seed":"","role_on":true`, `"access":{"sites":[],"dbs":["pgsql/proj"]}`} {
		if !strings.Contains(b, want) {
			t.Errorf("the list of accounts does not have %s: %s", want, b)
		}
	}
	for name, want := range map[string]int{strings.Repeat("é", 40): 200, strings.Repeat("é", 41): 400, "<b>": 400, `a\u0007`: 400} {
		n++
		if c, b := o.Post("/api/accounts", fmt.Sprintf(`{"name":"akun-%d","display_name":"%s"}`, n, name)); c != want {
			t.Errorf("display name %q: %d %s", name, c, b)
		}
	}
}

// Accounts with only sites, only databases, or only the sign-ins: each sees its own part, and nothing of the others.
func TestAccountsWithOneKindOfRight(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.App.Store.Audit("lain", "login_ok", "Safari · macOS", "203.0.113.9", o.Now())
	for _, x := range []struct {
		right store.Right
		want  map[string]int
	}{
		{store.RightView, map[string]int{"/api/sites": 200, "/api/sites/demo/settings": 200, "/api/sites/api/settings": 403, "/api/db": 403, "/api/db/pgsql/proj/dumps": 403}},
		{store.RightDBBackup, map[string]int{"/api/sites": 403, "/api/sites/demo/settings": 403, "/api/uptime": 403, "/api/db": 200, "/api/db/pgsql/proj/dumps": 200, "/api/db/pgsql/dev/dumps": 403, "/api/db/pgsql/proj/users": 403}},
		{store.RightLogins, map[string]int{"/api/sites": 403, "/api/sites/demo/settings": 403, "/api/db": 403, "/api/audit": 403, "/api/accounts": 403}},
	} {
		cookie, _ := withRights(t, o.App, x.right)
		for p, want := range x.want {
			if c, b := o.As(cookie, "", "GET", p, ""); c != want {
				t.Errorf("only %s, %s: %d, want %d: %s", x.right, p, c, want, b)
			}
		}
		_, b := o.As(cookie, "", "GET", "/api/security/logins", "")
		if all := x.right == store.RightLogins; strings.Contains(b, "203.0.113.9") != all || strings.Contains(b, `"all_users":true`) != all {
			t.Errorf("only %s, the sign-ins: %s", x.right, b)
		}
		_, b = o.As(cookie, "", "GET", "/api/me", "")
		if !strings.Contains(b, `"role":"operator"`) || !strings.Contains(b, `"role_name":"uji"`) || !strings.Contains(b, `"rights":["`+string(x.right)+`"]`) {
			t.Errorf("only %s: %s", x.right, b)
		}
		if _, b = o.As(cookie, "", "GET", "/api/db", ""); x.right == store.RightDBBackup && !strings.Contains(b, `"databases":{"mariadb":[],"mysql":[],"pgsql":["proj"]}`) {
			t.Errorf("databases: %s", b)
		}
	}
	// Sign-ins on a new device are always for the account itself to recognize.
	o.App.Store.DB.Exec("INSERT INTO login_new(at,usr,ip,ua) VALUES(?,'admin','203.0.113.9','')", o.Now().Unix())
	cookie, _ := withRights(t, o.App, store.RightLogins)
	if _, b := o.As(cookie, "", "GET", "/api/security/new-logins", ""); strings.Contains(b, "203.0.113.9") {
		t.Errorf("a new device of another account: %s", b)
	}
	if _, b := o.GetJSON("/api/me"); !strings.Contains(b, `"role":"admin"`) || !strings.Contains(b, `"role_name":"","role_seed":""`) || !strings.Contains(b, `"rights":`+jsonOf(store.AllRights)) {
		t.Errorf("admin: %s", b)
	}
}

// A role that is off, gone or damaged closes the account on every way in, with the same answer as a disabled account and a name that does not exist.
func TestNobodyGetsInWithARoleThatIsOff(t *testing.T) {
	const pass = "sandi-budi-panjang-789"
	for why, q := range map[string]string{"the account is off": "UPDATE users SET disabled=1 WHERE name='budi'", "the role is off": "UPDATE roles SET disabled=1 WHERE id=1",
		"the role is gone": "DELETE FROM roles WHERE id=1", "the rights cannot be read": "UPDATE roles SET rights='x' WHERE id=1"} {
		for _, twofa := range []bool{false, true} {
			o := testenv.NewOpsEnv(t, "")
			st := o.App.Store
			enc, err := crypto.Seal(testenv.TestKey, crypto.NewTOTPSecret())
			if err != nil {
				t.Fatal(err)
			}
			if err := st.AddAccount(store.NewAccount{Name: "budi", PassHash: crypto.HashPassword(pass), TOTPEnc: enc, Role: store.RoleRef{Kind: store.RoleOperator, ID: 1}, Access: store.Access{Sites: []string{"demo"}}}, 1); err != nil {
				t.Fatal(err)
			}
			if _, err := st.DB.Exec("UPDATE users SET must_change=0, totp_on=? WHERE name='budi'", twofa); err != nil {
				t.Fatal(err)
			}
			uid := st.GetUser("budi").ID
			device := st.AddTrusted(uid, "Safari", o.Now())
			login := func(name, cookie string) (int, string, string, string) {
				w := o.Do("POST", "/api/auth/login", `{"name":"`+name+`","password":"`+pass+`"}`, "", "", map[string]string{"Cookie": cookie})
				return w.Code, w.Body.String(), testenv.CookieOf(w), testenv.CsrfOf(w)
			}
			c, b, cookie, csrf := login("budi", "")
			if c != 200 || strings.Contains(b, "need_totp") != twofa {
				t.Fatal(c, b)
			}
			in, _ := st.NewSession(uid, "full", o.Now())
			if c, b := o.As(in, "", "GET", "/api/sites/demo/settings", ""); c != 200 {
				t.Fatal(c, b)
			}

			if _, err := st.DB.Exec(q); err != nil {
				t.Fatal(err)
			}
			if c, b := o.As(in, "", "GET", "/api/sites/demo/settings", ""); c != 401 {
				t.Errorf("%s: still signed in: %d %s", why, c, b)
			}
			if twofa { // the password was right a moment ago; the code is next
				if w := o.Do("POST", "/api/auth/totp", `{"code":"`+o.Code(0)+`"}`, cookie, csrf, nil); w.Code != 401 || testenv.CookieOf(w) != "" {
					t.Errorf("%s: the second step: %d %s", why, w.Code, w.Body)
				}
			}
			_, nobody, _, _ := login("tidak-ada", "")
			for how, with := range map[string]string{"password": "", "a trusted device": store.TrustCookie + "=" + device} {
				if c, b, cookie, _ := login("budi", with); c != 401 || b != nobody || cookie != "" {
					t.Errorf("%s, %s: %d %s (a name that does not exist: %s)", why, how, c, b, nobody)
				}
			}
		}
	}
}

func TestChangingARoleTakesEffectRightAway(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	id := newRole(t, o, "Tim", "view", "config")
	o.App.Store.CreateAccount("budi", "x", []byte("x"), store.RoleViewer, 1)
	sign := func() string {
		t.Helper()
		if c, b := o.Post("/api/accounts/budi/role", `{"role":"`+id+`","sites":["demo"]}`); c != 200 {
			t.Fatal(c, b)
		}
		cookie, _ := signedIn(t, o.App, "budi", o.Now())
		if c, b := o.As(cookie, "", "GET", "/api/sites/demo/config", ""); c != 200 {
			t.Fatal(c, b)
		}
		return cookie
	}
	cookie := sign()
	if c, b := o.Post("/api/roles/"+id, `{"name":"Tim baru","desc":"x","rights":["config","view"]}`); c != 200 {
		t.Fatal(c, b)
	}
	if c, _ := o.As(cookie, "", "GET", "/api/sites/demo/config", ""); c != 200 {
		t.Errorf("another name signed the account out: %d", c)
	}
	if c, b := o.Post("/api/roles/"+id, `{"name":"Tim baru","desc":"x","rights":["view"]}`); c != 200 {
		t.Fatal(c, b)
	}
	if c, _ := o.As(cookie, "", "GET", "/api/me", ""); c != 401 {
		t.Errorf("with other rights the session goes on: %d", c)
	}
	cookie, _ = signedIn(t, o.App, "budi", o.Now())
	if c, _ := o.As(cookie, "", "GET", "/api/sites/demo/config", ""); c != 403 {
		t.Errorf("the right was taken away: %d", c)
	}
	if c, b := o.Post("/api/roles/"+id+"/disable", `{}`); c != 200 {
		t.Fatal(c, b)
	}
	if c, _ := o.As(cookie, "", "GET", "/api/me", ""); c != 401 {
		t.Errorf("the role is off and the session goes on: %d", c)
	}
	if _, b := o.GetJSON("/api/accounts"); !strings.Contains(b, `"role":"`+id+`","role_name":"Tim baru","role_seed":"","role_on":false`) {
		t.Errorf("the list does not say that the role is off: %s", b)
	}
	// Whoever has it may still get other sites; it is not for anybody else.
	if c, b := o.Post("/api/accounts/budi/role", `{"role":"`+id+`","sites":["api"]}`); c != 200 {
		t.Errorf("%d %s", c, b)
	}
}

// Every other kind of account is refused by a route that only knows the two fixed ones, also one that a newer panel stored.
func TestAKindOfAccountThatIsNotKnownGetsNothing(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if _, err := o.App.Store.DB.Exec("UPDATE users SET role='auditor'"); err != nil {
		t.Fatal(err)
	}
	for _, rt := range server.Routes() {
		if rt.Level == core.Public || rt.Level == core.Pwd {
			continue
		}
		if w := o.Do(rt.Method, pathFor(rt, "demo", "pgsql/proj"), "{}", o.Cookie, o.Csrf, nil); w.Code != 401 {
			t.Errorf("%s %s: %d", rt.Method, rt.Path, w.Code)
		}
	}
}

// ---------- GET /api/sites: whether a site is isolated ----------

func TestTheListOfSitesSaysWhichAreIsolated(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.Isolate()
	plist := func(name, dir string) {
		o.SetFile("Library/LaunchAgents/com.lab.worker."+name+".plist", "<dict><key>WorkingDirectory</key><string>"+dir+"</string></dict>")
	}
	proxy := func(name string) {
		o.SetFile("sites/"+name+".conf", "server { location / { proxy_pass http://127.0.0.1:3100; } }")
		if err := os.MkdirAll(filepath.Join(o.App.Wwwroot, name), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	o.SetFile("sites/profil.conf", "server {\n    root "+o.Home+"/Developer/proj/public;\n}")
	o.SetFile("sites/blog.conf", "server {\n    root "+o.Home+"/Developer/blog;\n    fastcgi_pass unix:/opt/homebrew/var/run/php-fpm-dev-8.4.sock;\n}")
	o.SetFile("sites/luar.conf", "server {\n    root /Volumes/Data/luar;\n    fastcgi_pass unix:/opt/homebrew/var/run/php-fpm-dev-8.4.sock;\n}")
	proxy("toko")
	plist("toko", "/x/toko")
	proxy("satu")
	plist("satu-web", filepath.Join(o.App.Wwwroot, "satu"))
	proxy("dua")
	plist("dua-a", filepath.Join(o.App.Wwwroot, "dua"))
	plist("dua-b", filepath.Join(o.App.Wwwroot, "dua"))
	list := func() map[string]string {
		t.Helper()
		_, b := o.GetJSON("/api/sites")
		var d struct {
			Sites []struct{ Name, Isolate string }
		}
		if json.Unmarshal([]byte(b), &d) != nil {
			t.Fatal(b)
		}
		out := map[string]string{}
		for _, s := range d.Sites {
			out[s.Name] = s.Isolate
		}
		return out
	}
	before := o.Calls()
	want := map[string]string{"demo": "on", "blog": "off", "profil": "no", "luar": "no", "toko": "off", "satu": "off", "dua": "no", "api": "no", loginCopy: "no", "demo-fix-ongkir": "no"}
	got := list()
	for name, x := range want {
		if got[name] != x {
			t.Errorf("%s: %q, want %q", name, got[name], x)
		}
	}
	if ran := ranSince(o, before); strings.Contains(ran, "isolate") {
		t.Errorf("lab was asked: %s", ran)
	}
	o.SetFile("server/isolate/isolate.json", strings.Replace(testenv.IsolateRecord, `"trial_until":0`, `"trial_until":1800080000`, 1))
	if got := list()["demo"]; got != "trial" {
		t.Errorf("a trial: %q", got)
	}
	o.SetFile("server/isolate/isolate.json", "{")
	if got := list()["demo"]; got != "off" {
		t.Errorf("a damaged record must not say that a site is isolated: %q", got)
	}
	cookie, _ := withRights(t, o.App, store.AllRights...)
	if _, b := o.As(cookie, "", "GET", "/api/sites", ""); !strings.Contains(b, `"demo"`) || strings.Contains(b, `"isolate"`) {
		t.Errorf("only an admin is told: %s", b)
	}
}

// ---------- the general settings of a site ----------

func TestSettingsAskForThePasswordWhenTheSiteGoesSomewhereElse(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	twoProjects(o)
	php, proxy := testenv.WithExtra(o.GoodModel("php"), `"replace":true`), testenv.WithExtra(strings.Replace(o.GoodModel("proxy"), "3001", "3000", 1), `"replace":true`)
	moves := []struct{ why, site, model string }{
		{"another folder", "demo", strings.Replace(php, "/proj/public", "/proj/dist", 1)},
		{"another kind", "demo", testenv.WithExtra(o.GoodModel("statis"), `"replace":true`)},
		{"a port instead of a folder", "demo", proxy},
		{"another port", "api", strings.Replace(proxy, "3000", "3001", 1)},
	}
	stays := []struct{ why, site, model string }{
		{"nothing", "demo", php},
		{"another PHP version", "demo", strings.Replace(php, `"8.4"`, `"8.5"`, 1)},
		{"another limit", "demo", strings.Replace(php, `"max_body_mb":64`, `"max_body_mb":128`, 1)},
		{"the same port", "api", strings.Replace(proxy, `"gzip":false`, `"gzip":true`, 1)},
	}
	for _, x := range stays {
		if c, b := o.Settings(x.site, x.model); c != 200 {
			t.Errorf("%s needs no password: %d %s", x.why, c, b)
		}
	}
	for _, x := range moves {
		was, calls := o.SiteConf(x.site), o.Calls()
		if c, b := o.Settings(x.site, x.model); c != 403 || !strings.Contains(b, "err.core.password_reverification_required") || o.SiteConf(x.site) != was || o.Calls() != calls {
			t.Errorf("%s without the password: %d %s", x.why, c, b)
		}
	}
	o.Stepup()
	operate, _ := o.MkToken("operate")
	full, _ := o.MkToken("full")
	for _, x := range stays {
		if c, b := o.Bearer("POST", "/api/sites/"+x.site+"/settings", x.model, operate); c != 200 {
			t.Errorf("%s with an operate token: %d %s", x.why, c, b)
		}
	}
	files := map[string]string{"demo": o.SiteConf("demo"), "api": o.SiteConf("api")}
	for _, x := range moves {
		path := "/api/sites/" + x.site + "/settings"
		if c, b := o.Bearer("POST", path, x.model, operate); c != 403 || !strings.Contains(b, "err.core.action_needs_full_level") || o.SiteConf(x.site) != files[x.site] {
			t.Errorf("%s with an operate token: %d %s", x.why, c, b)
		}
		if c, b := o.Bearer("POST", path, x.model, full); c != 200 {
			t.Errorf("%s with a full token: %d %s", x.why, c, b)
		}
		o.SetFile("sites/"+x.site+".conf", files[x.site])
	}
	for _, x := range moves {
		if c, b := o.Settings(x.site, x.model); c != 200 {
			t.Errorf("%s with the password: %d %s", x.why, c, b)
		}
		o.SetFile("sites/"+x.site+".conf", files[x.site])
	}
}
