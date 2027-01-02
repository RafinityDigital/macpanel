package server_test

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/databases"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const slowJSON = `{"engine": "mysql", "state": "on", "why": "", "counts": "all", "threshold": 0.5, "restart": false, "sites": [], "can_on": false, "can_off": false, "can_clear": true, "since": 1798538000, "cut": false, "more": 0, "items": [{"db": "toko", "text": "SELECT * FROM orders2 WHERE email = ?", "hidden": false, "count": 2, "total_ms": 1300.5, "avg_ms": 650.2, "max_ms": 700, "rows_read": 40000, "rows_sent": 2, "bytes_read": null, "last": 1798538644, "hint": "scan"}]}`

const slowQueryLab = `case "$1 $2 $4" in "db slow --json") printf '%s' '` + slowJSON + `';; *) echo "OK: selesai";; esac`

func TestSlowQueriesAreForAdminsAndFullTokens(t *testing.T) {
	o := testenv.NewOpsEnv(t, slowQueryLab)
	o.Stepup()
	open := func(who string, want bool, code int, body string) {
		t.Helper()
		if want != (code == 200) || want != strings.Contains(body, "orders2") || !want && code != 403 {
			t.Errorf("%s: %d %s", who, code, body)
		}
	}
	code, body := o.GetJSON("/api/db/mysql/slow")
	open("admin", true, code, body)
	for _, scope := range []string{"read", "operate", "full"} {
		tok, _ := o.MkToken(scope)
		code, body := o.Bearer("GET", "/api/db/mysql/slow", "", tok)
		open("token "+scope, scope == "full", code, body)
	}
	if least, _ := core.TokenScope("GET", "/api/db/{engine}/slow"); least != "full" {
		t.Errorf("the route list says %q", least)
	}
	before := o.Calls()
	st := o.App.Store
	for _, role := range []string{store.RoleViewer, store.RoleOperator} {
		st.CreateAccount("budi-"+role, "x", []byte("x"), store.RoleViewer, 1)
		if _, err := st.DB.Exec("UPDATE users SET must_change=0, role=?, role_id=1 WHERE id=?", role, st.GetUser("budi-"+role).ID); err != nil {
			t.Fatal(err)
		}
		tok, ss := st.NewSession(st.GetUser("budi-"+role).ID, "full", o.Now())
		w := o.Do("GET", "/api/db/mysql/slow", "", tok, "", nil)
		open(role, false, w.Code, w.Body.String())
		if w := o.Do("POST", "/api/db/mysql/slow", `{"action":"clear","confirm":"mysql"}`, tok, ss.CSRF, nil); w.Code != 403 {
			t.Errorf("%s may change it: %d", role, w.Code)
		}
	}
	if o.Calls() != before {
		t.Errorf("the CLI was called for a refused account: %s", o.Calls()[len(before):])
	}
}

// The old route showed the log as it is, to every account and every token.
func TestTheRawSlowLogIsGone(t *testing.T) {
	o := testenv.NewOpsEnv(t, slowQueryLab)
	if code, _ := o.GetJSON("/api/dbcfg/mysql/slow"); code == http.StatusOK {
		t.Error("the raw slow log can still be read")
	}
}

func TestSlowQueriesSayTheyCannotBeRead(t *testing.T) {
	for name, lab := range map[string]string{
		"the CLI failed": "echo 'macpanel: gagal near budi' >&2; exit 1", "no JSON": "echo budi", "another engine": `echo '{"engine":"pgsql","state":"on"}'`, "unknown state": `echo '{"engine":"mysql","state":"budi"}'`,
	} {
		o := testenv.NewOpsEnv(t, lab)
		if code, body := o.GetJSON("/api/db/mysql/slow"); code != 502 || strings.Contains(body, "budi") {
			t.Errorf("%s: %d %s", name, code, body)
		}
	}
	o := testenv.NewOpsEnv(t, slowQueryLab)
	before := o.Calls()
	for _, engine := range []string{"redis", "MySQL", "mysql%20x", "--json", "%2e%2e"} {
		if code, _ := o.GetJSON("/api/db/" + engine + "/slow"); code != 400 && code != 404 {
			t.Errorf("%s: %d", engine, code)
		}
	}
	if o.Calls() != before {
		t.Errorf("the CLI was called: %s", o.Calls()[len(before):])
	}
}

func TestSlowQueriesChangeOnlyWithPasswordAndName(t *testing.T) {
	o := testenv.NewOpsEnv(t, slowQueryLab)
	o.GetJSON("/api/db/pgsql/slow")
	if c := o.Calls(); !strings.Contains(c, "[db][slow][pgsql][--json]") || strings.Contains(c, "--yes") {
		t.Fatalf("looking may only look: %s", c)
	}
	before := o.Calls()
	if code, _ := o.Post("/api/db/pgsql/slow", `{"action":"on","confirm":"pgsql"}`); code != 403 {
		t.Errorf("without the password: %d", code)
	}
	o.Stepup()
	for _, body := range []string{`{}`, `{"action":"on"}`, `{"action":"on","confirm":"mysql"}`, `{"action":"","confirm":"pgsql"}`, `{"action":"--yes","confirm":"pgsql"}`, `{"action":"ON","confirm":"pgsql"}`} {
		if code, b := o.Post("/api/db/pgsql/slow", body); code != 400 {
			t.Errorf("%s: %d %s", body, code, b)
		}
	}
	if o.Calls() != before {
		t.Fatalf("the CLI was called: %s", o.Calls()[len(before):])
	}
	for _, act := range []string{"on", "off", "clear"} {
		code, b := o.Post("/api/db/pgsql/slow", `{"action":"`+act+`","confirm":"pgsql"}`)
		if code != 202 {
			t.Fatalf("%s: %d %s", act, code, b)
		}
		o.WaitJob(testenv.JobID(t, b))
		if !strings.Contains(o.Calls(), "[db][slow][pgsql]["+act+"][--yes]") {
			t.Errorf("%s: %s", act, o.Calls())
		}
	}
}

// The log file of MySQL holds real data of customers: deleting it needs the password and the name, is only there for MySQL, and is in the audit trail.
func TestDeletingTheSlowLogOfMySQL(t *testing.T) {
	o := testenv.NewOpsEnv(t, slowQueryLab)
	const body = `{"action":"clear-log","confirm":"mysql"}`
	before := o.Calls()
	if code, _ := o.Post("/api/db/mysql/slow", body); code != 403 {
		t.Errorf("without the password: %d", code)
	}
	o.Stepup()
	for path, b := range map[string]string{"/api/db/mysql/slow": `{"action":"clear-log","confirm":"mariadb"}`, "/api/db/mariadb/slow": `{"action":"clear-log","confirm":"mariadb"}`, "/api/db/pgsql/slow": `{"action":"clear-log","confirm":"pgsql"}`} {
		if code, out := o.Post(path, b); code != 400 {
			t.Errorf("%s %s: %d %s", path, b, code, out)
		}
	}
	if o.Calls() != before {
		t.Fatalf("the CLI was called: %s", o.Calls()[len(before):])
	}
	code, b := o.Post("/api/db/mysql/slow", body)
	if code != 202 {
		t.Fatalf("%d %s", code, b)
	}
	if j := o.WaitJob(testenv.JobID(t, b)); j.Action != "db_slow clear-log mysql" || !strings.Contains(o.Calls(), "[db][slow][mysql][clear-log][--yes]") {
		t.Errorf("%+v %s", j, o.Calls())
	}
	if _, audit := o.GetJSON("/api/audit"); !strings.Contains(audit, "db_slow") || !strings.Contains(audit, "clear-log mysql") {
		t.Errorf("not in the audit trail: %s", audit)
	}
}

func TestOnlyAnAdminDeletesTheSlowLog(t *testing.T) {
	for _, role := range []string{"viewer", "operator"} {
		o := testenv.NewOpsEnv(t, slowQueryLab)
		o.Stepup()
		if _, err := o.App.Store.DB.Exec("UPDATE users SET role=?, role_id=1", role); err != nil {
			t.Fatal(err)
		}
		if code, b := o.Post("/api/db/mysql/slow", `{"action":"clear-log","confirm":"mysql"}`); code != 403 {
			t.Errorf("%s: %d %s", role, code, b)
		}
		if strings.Contains(o.Calls(), "clear-log") {
			t.Errorf("%s: the CLI was called", role)
		}
	}
}

func TestTheSettingsPassOnTheSizeOfTheLog(t *testing.T) {
	o := testenv.NewOpsEnv(t, `echo '{"engine":"mysql","keys":[{"key":"slow_query_log","value":"1","live":"1","hint":"","file":"/x/macpanel-slow.log","size":12400000},{"key":"max_connections","value":"","live":"151","hint":""}]}'`)
	if code, b := o.GetJSON("/api/dbcfg/mysql"); code != 200 || strings.Count(b, `"size"`) != 1 || !strings.Contains(b, `"size":12400000`) {
		t.Errorf("%d %s", code, b)
	}
}

// The CLI masks the values. When it ever misses one, the panel hides the whole text.
func TestATextWithAValueInItIsHidden(t *testing.T) {
	one := func(text string) databases.SlowQuery {
		var l map[string]any
		if err := json.Unmarshal([]byte(slowJSON), &l); err != nil {
			t.Fatal(err)
		}
		l["items"].([]any)[0].(map[string]any)["text"] = text
		b, _ := json.Marshal(l)
		got, ok := databases.ParseSlow("mysql", string(b))
		if !ok || len(got.Items) != 1 {
			t.Fatalf("%q: %v %+v", text, ok, got)
		}
		return got.Items[0]
	}
	for _, text := range []string{"SELECT 'budi'", "SELECT a WHERE id = 42", "42", "SELECT a WHERE x = -5", "SELECT é", "SELECT a\nFROM t", "SELECT a WHERE x = 'budi", strings.Repeat("a", 1501)} {
		if q := one(text); q.Text != "" || !q.Hidden || q.Hint != "" {
			t.Errorf("%q is shown: %+v", text, q)
		}
	}
	for _, text := range []string{"SELECT a1, t2.b FROM t2 WHERE x = ? AND y IN (...)", "SELECT `a` FROM `my-db`.`t_3` LIMIT ?", `SELECT "a" FROM "t" WHERE x->>? = ?`} {
		if q := one(text); q.Text != text || q.Hidden {
			t.Errorf("%q is hidden", text)
		}
	}
}

func TestALongListIsCut(t *testing.T) {
	item := `{"db":"toko","text":"SELECT a","count":1}`
	l, ok := databases.ParseSlow("mysql", `{"engine":"mysql","state":"on","items":[`+strings.Repeat(item+",", 80)+item+`]}`)
	if !ok || len(l.Items) != 50 {
		t.Errorf("%v, %d queries", ok, len(l.Items))
	}
}

func TestSlowListsHaveTheSameLimitsInGoAndPython(t *testing.T) {
	number := func(file, pattern string) string {
		b, err := os.ReadFile(filepath.Join("../..", file))
		if err != nil {
			t.Fatal(err)
		}
		m := regexp.MustCompile(pattern).FindStringSubmatch(string(b))
		if m == nil {
			t.Fatalf("%s: %s is gone", file, pattern)
		}
		return m[1]
	}
	const goFile = "internal/databases/slow.go"
	if a, b := number(goFile, `slowMax\s+= (\d+)`), number("cli/labcli/dbslow.py", `ROWS_MAX = (\d+)`); a != b {
		t.Errorf("rows: %s in Go, %s in Python", a, b)
	}
	if a, b := number(goFile, `slowTextMax = (\d+)`), number("cli/labcli/sqlmask.py", `TEXT_MAX = (\d+)`); a != b {
		t.Errorf("text: %s in Go, %s in Python", a, b)
	}
}
