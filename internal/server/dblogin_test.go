package server_test

import (
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/databases"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const (
	loginPath = "/api/dbroot/mysql/login"
	loginGood = "sandi-benar-benar"
	loginBad  = "sandi-salah-salah"
)

// loginLab answers like `macpanel db login`: 3 for a password that the server refuses.
const loginLab = `case "$1 $2" in
"db login") case "$line" in ` + loginGood + `) echo '{"ok": true, "engine": "mysql", "saved": true}';; *) echo "macpanel: MySQL menolak kata sandi ini. Tidak ada yang berubah" >&2; exit 3;; esac;;
*) echo "ok";; esac`

func passBody(pw string) string { return `{"password":"` + pw + `"}` }

func TestTheStoredDatabasePasswordIsReplaced(t *testing.T) {
	o := testenv.NewOpsEnv(t, loginLab)
	if c, b := o.Post(loginPath, passBody(loginGood)); c != 403 || !strings.Contains(b, "kata sandi ulang") || strings.Contains(o.Calls(), "[login]") {
		t.Fatalf("without step-up: %d %s %s", c, b, o.Calls())
	}
	o.Stepup()
	gen := o.App.MutGen.Load()
	c, b := o.Post(loginPath, passBody(loginBad))
	if c != 422 || !strings.Contains(b, "MySQL menolak kata sandi ini. Tidak ada yang berubah") || !strings.Contains(b, "err.databases.password_refused") {
		t.Errorf("refused: %d %s", c, b)
	}
	if o.App.MutGen.Load() != gen {
		t.Error("nothing changed, so nothing has to be read again")
	}
	if c, b := o.Post(loginPath, passBody(loginGood)); c != 200 || strings.TrimSpace(b) != `{"ok":true}` {
		t.Errorf("accepted: %d %s", c, b)
	}
	if o.App.MutGen.Load() == gen {
		t.Error("the caches still hold what was read with the old password")
	}
	if n := strings.Count(o.Calls(), "CALL:[db][login][mysql][--password-stdin] STDIN=["+loginGood+"]"); n != 1 {
		t.Errorf("the call: %s", o.Calls())
	}
	_, audit := o.GetJSON("/api/audit")
	for _, want := range []string{"dbroot_login", "mysql -\\u003e gagal", "mysql -\\u003e ok"} {
		if !strings.Contains(audit, want) {
			t.Errorf("not in the audit trail: %s in %s", want, audit)
		}
	}
	noPassword(t, o.App, o.Home, argvOnly(o.Calls()), loginGood, loginBad)
}

// noPassword looks in everything that the panel keeps: the audit trail and the jobs (both in its database), the files next to it, and the arguments of the CLI.
func noPassword(t *testing.T, a *core.App, home, argv string, secrets ...string) {
	t.Helper()
	var kept strings.Builder
	kept.WriteString(argv)
	for _, q := range []string{"SELECT usr||action||detail FROM audit", "SELECT action||output FROM jobs"} {
		rows, err := a.Store.DB.Query(q)
		if err != nil {
			t.Fatal(err)
		}
		for rows.Next() {
			var s string
			if err := rows.Scan(&s); err != nil {
				t.Fatal(err)
			}
			kept.WriteString(s)
		}
		rows.Close()
	}
	_ = filepath.WalkDir(home, func(p string, d os.DirEntry, err error) error {
		if err == nil && d.Type().IsRegular() && !slices.Contains([]string{"calls.log", "lab.sh"}, d.Name()) { // the fake CLI and its record
			b, _ := os.ReadFile(p)
			kept.Write(b)
		}
		return nil
	})
	for _, s := range secrets {
		if strings.Contains(kept.String(), s) {
			t.Errorf("the password %q was kept somewhere", s)
		}
	}
}

func TestOnlyAnAdminInTheBrowserGivesTheDatabasePassword(t *testing.T) {
	o := testenv.NewOpsEnv(t, loginLab)
	o.Stepup()
	full, _ := o.MkToken("full")
	if c, b := o.Bearer("POST", loginPath, passBody(loginGood), full); c != 403 {
		t.Errorf("a full token: %d %s", c, b)
	}
	st := o.App.Store
	for _, role := range []string{store.RoleViewer, store.RoleOperator} {
		st.CreateAccount("budi-"+role, "x", []byte("x"), store.RoleViewer, 1)
		if _, err := st.DB.Exec("UPDATE users SET must_change=0, role=?, role_id=1 WHERE id=?", role, st.GetUser("budi-"+role).ID); err != nil {
			t.Fatal(err)
		}
		tok, ss := st.NewSession(st.GetUser("budi-"+role).ID, "full", o.Now())
		if _, err := st.DB.Exec("UPDATE sessions SET stepup=?", o.Now().Add(time.Hour).Unix()); err != nil {
			t.Fatal(err)
		}
		if w := o.Do("POST", loginPath, passBody(loginGood), tok, ss.CSRF, nil); w.Code != 403 {
			t.Errorf("%s: %d %s", role, w.Code, w.Body.String())
		}
		// the handler refuses them by itself too, should the route ever be opened to more accounts
		r := httptest.NewRequest("POST", loginPath, strings.NewReader(passBody(loginGood)))
		r.SetPathValue("engine", "mysql")
		w := httptest.NewRecorder()
		ss.Role = role
		databases.DBRootLogin(o.App, w, r, ss)
		if w.Code != 403 || !strings.Contains(w.Body.String(), "hanya admin") {
			t.Errorf("%s, handler: %d %s", role, w.Code, w.Body.String())
		}
	}
	if strings.Contains(o.Calls(), "[login]") {
		t.Errorf("the CLI was called: %s", o.Calls())
	}
}

func TestBadRequestsDoNotReachTheDatabase(t *testing.T) {
	o := testenv.NewOpsEnv(t, loginLab)
	o.Stepup()
	for path, body := range map[string]string{
		"/api/dbroot/redis/login": passBody(loginGood), "/api/dbroot/--json/login": passBody(loginGood), loginPath: `{}`, loginPath + "?a": passBody(""),
		loginPath + "?b": `{"password":"satu\ndua"}`, loginPath + "?c": `{"password":"satu\u0000dua"}`, loginPath + "?d": passBody(strings.Repeat("a", 257)),
	} {
		if c, b := o.Post(path, body); c != 400 {
			t.Errorf("%s %.40s: %d %s", path, body, c, b)
		}
	}
	if strings.Contains(o.Calls(), "[login]") {
		t.Errorf("the CLI was called: %s", o.Calls())
	}
}

// Five wrong ones per engine in 15 minutes, for all accounts together: an admin can make another account.
func TestDatabasePasswordsCannotBeGuessed(t *testing.T) {
	o := testenv.NewOpsEnv(t, "sleep 0.2; "+loginLab)
	o.Stepup()
	codes := burst(12, func() *httptest.ResponseRecorder {
		return o.Do("POST", loginPath, passBody(loginBad), o.Cookie, o.Csrf, nil)
	})
	if n := strings.Count(o.Calls(), "[login]"); n != core.MaxPerUser || codes[422] != core.MaxPerUser || codes[429] != 12-core.MaxPerUser {
		t.Fatalf("%d guesses were passed on: %v", n, codes)
	}
	st := o.App.Store
	st.CreateAccount("kedua", "x", []byte("x"), store.RoleAdmin, 1)
	if _, err := st.DB.Exec("UPDATE users SET must_change=0"); err != nil {
		t.Fatal(err)
	}
	tok, ss := st.NewSession(st.GetUser("kedua").ID, "full", o.Now())
	if _, err := st.DB.Exec("UPDATE sessions SET stepup=?", o.Now().Add(time.Hour).Unix()); err != nil {
		t.Fatal(err)
	}
	if w := o.Do("POST", loginPath, passBody(loginGood), tok, ss.CSRF, nil); w.Code != 429 || w.Header().Get("Retry-After") == "" {
		t.Errorf("a second admin has guesses of its own: %d %s", w.Code, w.Body.String())
	}
	if c, _ := o.Post("/api/dbroot/pgsql/login", passBody(loginGood)); c != 200 {
		t.Errorf("another engine is locked too: %d", c)
	}
	if c, _ := o.GetJSON("/api/me"); c != 200 {
		t.Error("the account itself must not be locked")
	}
	o.Advance(core.LockWindow + time.Second)
	o.Stepup()
	if c, b := o.Post(loginPath, passBody(loginGood)); c != 200 {
		t.Errorf("after the window: %d %s", c, b)
	}
}

// A stopped server says nothing about the password, so it costs no attempt.
func TestOnlyARefusedPasswordCounts(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$line" in `+loginBad+`) exit 3;; esac; echo "macpanel: MySQL sedang mati. Nyalakan dulu, lalu ulangi" >&2; exit 1`)
	o.Stepup()
	for range core.MaxPerUser * 2 {
		if c, b := o.Post(loginPath, passBody(loginGood)); c != 422 || !strings.Contains(b, "MySQL sedang mati. Nyalakan dulu, lalu ulangi") || strings.Contains(b, "macpanel:") {
			t.Fatalf("%d %s", c, b)
		}
	}
	for range core.MaxPerUser {
		o.Post(loginPath, passBody(loginBad))
	}
	if c, _ := o.Post(loginPath, passBody(loginGood)); c != 429 {
		t.Errorf("not locked: %d", c)
	}
}

// If the CLI ever repeated the password, nobody would see it, also not as a gap in a sentence.
func TestAPasswordInTheOutputIsNotPassedOn(t *testing.T) {
	const fallback = "err.databases.password_not_checked"
	for pw, says := range map[string]string{
		loginGood: "macpanel: near '$line'", "token=satu dua tiga": "macpanel: near '$line'", "root": "macpanel: akun root dikunci", "tanpa-nama": "Traceback $line", "tanpa-gema": "Traceback: near line 7",
		"panjang-sekali": "macpanel: " + strings.Repeat("x y ", 100),
	} {
		o := testenv.NewOpsEnv(t, `echo "`+says+`" >&2; exit 1`)
		o.Stepup()
		c, b := o.Post(loginPath, passBody(pw))
		if c != 422 || !strings.Contains(b, fallback) || strings.Contains(b, "dua tiga") || strings.Contains(b, "near") || strings.Contains(b, "disamarkan") {
			t.Errorf("%s: %d %s", pw, c, b)
		}
		if pw != "root" {
			noPassword(t, o.App, o.Home, argvOnly(o.Calls()), pw)
		}
	}
}

func TestTheDatabasePasswordWaitsForALongAction(t *testing.T) {
	old := core.QuickWait
	core.QuickWait = 50 * time.Millisecond
	defer func() { core.QuickWait = old }()
	o := testenv.NewOpsEnv(t, loginLab)
	o.Stepup()
	o.App.Mu.Lock()
	for range core.MaxPerUser + 1 {
		if c, b := o.Post(loginPath, passBody(loginBad)); c != 409 {
			t.Errorf("%d %s", c, b)
		}
	}
	o.App.Mu.Unlock()
	if strings.Contains(o.Calls(), "[login]") {
		t.Error("the CLI ran next to another action")
	}
	if c, _ := o.Post(loginPath, passBody(loginGood)); c != 200 {
		t.Errorf("a request that never ran used up an attempt: %d", c)
	}
}
