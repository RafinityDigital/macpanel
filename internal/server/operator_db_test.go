package server_test

import (
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// A command that finds the name of a database in the project gets the databases of the operator who asks; lab compares them (cli/labcli/dbaccess.py). An operator
// without any gets an empty list, which is not the same as none. Nothing is added for an admin.
func TestCommandsThatTouchADatabaseCarryWhatTheOperatorMayManage(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	st := o.App.Store
	st.CreateAccount("budi", "x", []byte("x"), store.RoleViewer, 1)
	o.Stepup()
	admin, csrf := o.Cookie, o.Csrf
	requests := []struct{ method, path, body, want string }{
		{"GET", "/api/sites/demo/previews/check", "", "[preview][check][demo][--json]"},
		{"POST", "/api/sites/demo/previews", `{"branch":"feature/keranjang","data":"copy","uploads":true}`, "[preview][create][demo][--branch][feature/keranjang][--data][copy][--uploads]"},
		{"POST", "/api/sites/demo/previews", `{"branch":"b","data":"empty"}`, "[preview][create][demo][--branch][b][--data][empty]"},
		{"POST", "/api/sites/" + loginCopy + "/preview/refill", `{}`, "[preview][refill][" + loginCopy + "]"},
		{"POST", "/api/sites/demo/deploy", `{"steps":["git_pull","artisan_migrate"]}`, "[deploy][run][demo][git_pull,artisan_migrate]"},
		{"POST", "/api/sites/demo/deploy/rollback", `{"id":"20270101-000000","what":"database"}`, "[deploy][restore-db][demo][20270101-000000]"},
		{"POST", "/api/sites/demo/laravel", `{"db":"pgsql"}`, "[laravel][setup][demo][--db][pgsql]"},
	}
	for _, who := range []struct{ name, dbs, more string }{{"admin", "", ""}, {"no database", `[]`, "[--only-db][]"}, {"one database", `["pgsql/proj"]`, "[--only-db][pgsql/proj]"}} {
		o.Cookie, o.Csrf = admin, csrf
		if who.dbs != "" {
			if code, b := o.Post("/api/accounts/budi/role", `{"role":"`+manager+`","sites":["demo"],"dbs":`+who.dbs+`}`); code != 200 {
				t.Fatal(who.name, code, b)
			}
			if _, err := st.DB.Exec("UPDATE users SET must_change=0"); err != nil {
				t.Fatal(err)
			}
			tok, ss := st.NewSession(st.GetUser("budi").ID, "full", o.Now())
			st.SetStepUp(st.GetSession(tok, o.Now(), 0).ID, o.Now().Add(time.Hour))
			o.Cookie, o.Csrf = tok, ss.CSRF
		}
		for _, c := range requests {
			before := o.Calls()
			code, b := 0, ""
			if c.method == "GET" {
				code, b = o.GetJSON(c.path)
			} else {
				code, b = o.Post(c.path, c.body)
			}
			o.App.BG.Wait()
			if got := strings.TrimSpace(ranSince(o, before)); code/100 != 2 || got != c.want+who.more {
				t.Errorf("%s, %s %s: %d %s\n ran %s\nwant %s", who.name, c.method, c.path, code, b, got, c.want+who.more)
			}
		}
	}
}
