package server_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func blocked(t *testing.T, a *core.App, ip string, ago time.Duration) {
	t.Helper()
	at := a.Now().Add(-ago).Unix()
	if err := a.Store.AddGuard(store.GuardEvent{T: at, Kind: "block", IP: ip, CC: "SG", Until: at + 3600, Why: "secret", Sites: []string{"demo"}, N: 20,
		Signs: []store.GuardSign{{T: at, Site: "demo", What: "secret", Path: "/.env", Status: 403}}}); err != nil {
		t.Fatal(err)
	}
}

func writeGuard(t *testing.T, a *core.App, text string) {
	t.Helper()
	dir := filepath.Join(a.NginxDir, "guard")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	put(t, dir, "guard.json", text)
}

func TestTheBellShowsBlocksAndTheEmergencyMode(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	show := func() string {
		o.Advance(overview.AlertsTTL + time.Second)
		list, _ := overview.CurrentAlerts(o.App)
		out := []string{}
		for _, x := range list {
			if strings.HasPrefix(x.ID, "guard") || x.ID == "urgent" {
				out = append(out, fmt.Sprintf("%s/%s/%s/%v/%s", x.ID, x.Level, x.Code, x.Args["n"], x.Link))
			}
		}
		return strings.Join(out, " ")
	}
	if got := show(); got != "" {
		t.Fatal(got)
	}
	blocked(t, o.App, "203.0.113.1", 20*time.Hour)
	blocked(t, o.App, "203.0.113.1", 19*time.Hour)
	blocked(t, o.App, "203.0.113.2", time.Hour)
	if got := show(); got != "guard_block/warn/guard.block/2/#/waf/blokir" {
		t.Errorf("addresses, not blocks: %s", got)
	}
	o.Advance(5 * time.Hour)
	if got := show(); got != "guard_block/warn/guard.block/1/#/waf/blokir" {
		t.Errorf("after 24 hours: %s", got)
	}
	rows, err := o.App.Store.GuardEvents(0, o.Now().Unix(), 1)
	if err != nil || o.App.Store.EndGuard([]int64{rows[0].ID}, "admin", "", o.Now().Unix()) != nil {
		t.Fatal(err)
	}
	if got := show(); got != "" {
		t.Errorf("the owner has dealt with it: %s", got)
	}
	for i := range 20 {
		blocked(t, o.App, fmt.Sprintf("198.51.100.%d", i), 0)
	}
	if got := show(); got != "guard_block/warn/guard.block/20/#/waf/blokir guard_many/bad/guard.many/20/#/waf" {
		t.Error(got)
	}
	o.Advance(10 * time.Minute)
	if got := show(); got != "guard_block/warn/guard.block/20/#/waf/blokir" {
		t.Errorf("the wave is over: %s", got)
	}
	if err := o.App.Store.ForgetGuard("", o.Now().Unix()); err != nil {
		t.Fatal(err)
	}
	for _, c := range [][2]string{
		{`{"urgent":{"level":"maint","at":1}}`, "urgent/warn/guard.maint/<nil>/#/waf"},
		{`{"urgent":{"level":"cut","at":1}}`, "urgent/warn/guard.cut/<nil>/#/waf"},
		{`{"urgent"`, "urgent/warn/guard.cut/<nil>/#/waf"}, // cannot be read: what is known stays
		{`{"urgent":{"level":"","at":1}}`, ""},
		{`{"urgent":"rusak"}`, "urgent/warn/guard.cut/<nil>/#/waf"},
		{`{}`, ""},
	} {
		writeGuard(t, o.App, c[0])
		if got := show(); got != c[1] {
			t.Errorf("%s: %q, want %q", c[0], got, c[1])
		}
	}
}

// The first message goes out at once, then one an hour with how many there were, without an address or a page in it.
func TestThePhoneIsToldAboutBlocksWithoutAddresses(t *testing.T) {
	n, tick, _, _, env := setupNotify(t, "bad")
	app := testenv.AppOf(env)
	o := env.(interface {
		Now() time.Time
		Advance(time.Duration)
	})
	guard := func(d time.Duration) int { o.Advance(d); overview.GuardTick(app, o.Now()); return n.f.n() }
	tick(50) // the alerts from before the messages were turned on are not sent
	if guard(0) != 0 {
		t.Fatal("nothing happened yet")
	}
	blocked(t, app, "203.0.113.7", 0)
	if guard(time.Second) != 1 || !strings.Contains(n.f.last().Body, "1 alamat") {
		t.Fatalf("%+v", n.f.last())
	}
	for i := range 30 {
		blocked(t, app, fmt.Sprintf("2001:db8:0:%d::/64", i), 0)
		guard(time.Minute)
	}
	if n.f.n() != 1 {
		t.Fatalf("%d messages within the hour", n.f.n())
	}
	if guard(30*time.Minute) != 2 || !strings.Contains(n.f.last().Body, "30 alamat") {
		t.Fatalf("%d %+v", n.f.n(), n.f.last())
	}
	if guard(3*time.Hour) != 2 {
		t.Error("no news, no message")
	}
	// The card in Alerts is the same news, so it does not go out a second time, also with the lowest level.
	if err := app.Store.SetSetting("notify_min", "warn"); err != nil {
		t.Fatal(err)
	}
	writeGuard(t, app, `{"urgent":{"level":"maint","at":1}}`)
	for range 4 {
		tick(50)
	}
	for _, m := range n.f.msgs {
		if text := m.Title + " " + m.Body; regexp.MustCompile(`203\.0|2001:|/64|\.env|secret|demo`).MatchString(text) {
			t.Errorf("this must stay on the Mac: %q", text)
		} else if m.Path == "" || strings.Contains(text, "Mode darurat") || strings.Contains(text, "Ada alamat yang diblokir") {
			t.Errorf("twice: %q", text)
		}
	}
	// A server that does not answer is asked again later, and in the language that was chosen.
	if err := app.Store.SetSetting("notify_lang", "en"); err != nil {
		t.Fatal(err)
	}
	n.f.setCode(500)
	blocked(t, app, "203.0.113.9", 0)
	before := n.f.n()
	guard(time.Second)
	guard(time.Second)
	if n.f.n() != before+1 {
		t.Errorf("%d tries", n.f.n()-before)
	}
	n.f.setCode(200)
	guard(6 * time.Minute)
	if m := n.f.last(); n.f.n() != before+2 || !strings.Contains(m.Body, "1 address was blocked") || strings.Contains(m.Body, "alamat") {
		t.Errorf("%+v", m)
	}
	// After the data was deleted the next block is still news, also when it comes at once.
	o.Advance(2 * time.Hour)
	if err := app.Store.ForgetGuard("", o.Now().Unix()); err != nil {
		t.Fatal(err)
	}
	blocked(t, app, "203.0.113.10", 0)
	if guard(time.Second) != before+3 {
		t.Error("the first block after the data was deleted")
	}
	// Whoever turns the messages on later does not get what was before.
	if err := app.Store.SetSetting("notify_enabled", ""); err != nil {
		t.Fatal(err)
	}
	blocked(t, app, "203.0.113.11", 0)
	guard(2 * time.Hour)
	if err := app.Store.SetSetting("notify_enabled", "1"); err != nil {
		t.Fatal(err)
	}
	if guard(2*time.Hour) != before+3 {
		t.Error("old news")
	}
}

const guardLab = `case "$1 $2" in
"public status") cat "$HOME/public.json";;
"public emergency") cat "$HOME/emergency.json";;
"public check") cat "$HOME/check.json" || { echo "macpanel: rusak" >&2; exit 1; };;
"waf test") cat "$HOME/test.json" || { echo "macpanel: situs ini sedang dijeda; aktifkan dulu, lalu coba lagi" >&2; exit 1; };;
*) echo "OK: $1 $2";; esac`

func TestThePublicPageOfASiteSaysWhoCanGetIn(t *testing.T) {
	o := testenv.NewOpsEnv(t, guardLab)
	get := func() (out struct {
		Auth struct {
			On, Site bool
			Users    int
		}
		Reach     *bool
		WaitSince int64 `json:"wait_since"`
		Urgent    core.Urgent
	}) {
		t.Helper()
		if c, b := o.GetJSON("/api/sites/demo/public"); c != 200 || json.Unmarshal([]byte(b), &out) != nil {
			t.Fatalf("%d %s", c, b)
		}
		return out
	}
	put(t, o.Home, "public.json", `{"installed":true,"tunnels":[],"domain":{"domain":"","state":"off"}}`)
	if d := get(); d.Auth.On || d.Auth.Site || d.Auth.Users != 0 || d.Reach != nil || d.Urgent.Level != "" {
		t.Errorf("an older CLI: %+v", d)
	}
	o.Stepup()
	if c, b := o.Post("/api/sites/demo/auth/users", `{"user":"budi","password":"kata-sandi-1"}`); c != 200 {
		t.Fatal(c, b)
	}
	put(t, o.Home, "public.json", `{"installed":true,"auth":["demo"],"urgent":{"level":"maint","at":5},"tunnels":[{"site":"demo","active":true,"url":"https://abc-def.trycloudflare.com","reach":false,"wait_since":99}],"domain":{"domain":"","state":"off"}}`)
	if d := get(); !d.Auth.On || d.Auth.Site || d.Auth.Users != 1 || d.Reach == nil || *d.Reach || d.WaitSince != 99 || d.Urgent != (core.Urgent{Level: "maint", At: 5}) {
		t.Errorf("%+v", d)
	}
	// The last user has to stay as long as the public address asks for a password, or nobody gets in anymore.
	writeGuard(t, o.App, `{"public":{"demo":{"https":true,"auth":true}}}`)
	if c, b := o.Post("/api/sites/demo/auth/users/budi/remove", `{}`); c != 400 || !strings.Contains(b, "err.sites.last_user_public") {
		t.Errorf("%d %s", c, b)
	}
	writeGuard(t, o.App, `{"public":{"demo":{"https":true,"auth":false}}}`)
	if c, b := o.Post("/api/sites/demo/auth/users/budi/remove", `{}`); c != 200 {
		t.Errorf("%d %s", c, b)
	}
	for body, want := range map[string]int{`{}`: 400, `{"on":"x"}`: 400, `{"on":true}`: 200, `{"on":false}`: 200} {
		if c, b := o.Post("/api/sites/demo/public/auth", body); c != want {
			t.Errorf("%s: %d %s", body, c, b)
		}
	}
	for _, want := range []string{"[public][auth][demo][on]", "[public][auth][demo][off]"} {
		if strings.Count(o.Calls(), want) != 1 {
			t.Errorf("%s: %s", want, o.Calls())
		}
	}
}

func TestWhatIsCheckedBeforeOpeningAndTheTestOfTheRules(t *testing.T) {
	o := testenv.NewOpsEnv(t, guardLab)
	o.Stepup()
	const check, try = "/api/sites/demo/public/check", "/api/sites/demo/waf/test"
	if c, b := o.GetJSON(check); c != 502 {
		t.Errorf("not known is not the same as good: %d %s", c, b)
	}
	put(t, o.Home, "check.json", `{"items":[{"id":"debug","level":"bad","detail":"APP_DEBUG"},{"id":"files","level":"bad","detail":"a.sql, PASSWORD=rahasia1"},{"id":"X","level":"bad"},{"id":"waf","level":"aneh"},{"id":"hot","level":"ok","detail":""}]}`)
	if c, b := o.GetJSON(check); c != 200 || strings.TrimSpace(b) != `{"items":[{"id":"debug","level":"bad","detail":"APP_DEBUG"},{"id":"files","level":"bad","detail":"a.sql, PASSWORD= [disamarkan]"},{"id":"hot","level":"ok","detail":""}]}` {
		t.Errorf("%d %s", c, b)
	}
	if c, b := o.Post(try, `{}`); c != 422 || !strings.Contains(b, `"error":"situs ini sedang dijeda; aktifkan dulu, lalu coba lagi"`) {
		t.Errorf("%d %s", c, b)
	}
	put(t, o.Home, "test.json", `{"ok":true,"mode":"block","auto":true,"checks":[{"id":"secret","result":"stopped"},{"id":"env","result":"aneh"},{"id":"git","result":"passed"}]}`)
	if c, b := o.Post(try, `{}`); c != 200 || strings.TrimSpace(b) != `{"ok":true,"mode":"block","auto":true,"checks":[{"id":"secret","result":"stopped"},{"id":"git","result":"passed"}]}` {
		t.Errorf("%d %s", c, b)
	}
	if rows := o.App.Store.RecentAudit(2); rows[0].Action != "waf_test" || rows[0].Detail != "demo -> ok" || rows[1].Detail != "demo -> gagal" {
		t.Errorf("%+v", rows)
	}
}

func TestTheEmergencyPageIsReadCarefully(t *testing.T) {
	o := testenv.NewOpsEnv(t, guardLab)
	const p = "/api/public/emergency"
	if c, _ := o.GetJSON(p); c != 502 {
		t.Error(c)
	}
	put(t, o.Home, "emergency.json", `{"level":"aneh","at":7,"open":[{"site":"demo","url":"https://a.contoh.com","kind":"fixed","forever":true},{"site":"../x","url":"https://a.contoh.com"},{"site":"api","url":"javascript:alert(1)","kind":"x"}],"lost":["toko","../y"],"hook":true}`)
	if c, b := o.GetJSON(p); c != 200 || strings.TrimSpace(b) != `{"level":"cut","at":7,"open":[{"site":"demo","url":"https://a.contoh.com","kind":"fixed","forever":true},{"site":"api","url":"","kind":"temp","forever":false}],"lost":["toko"],"hook":true}` {
		t.Errorf("a level that is not known is the strict one: %d %s", c, b)
	}
	put(t, o.Home, "emergency.json", `{"level":"","at":0}`)
	if c, b := o.GetJSON(p); c != 200 || strings.TrimSpace(b) != `{"level":"","at":0,"open":[],"lost":[],"hook":false}` {
		t.Errorf("%d %s", c, b)
	}
}

// Who may see the history is who may see the page with the same addresses; who may change something is an admin.
func TestWhoMayUseTheGuard(t *testing.T) {
	o := testenv.NewOpsEnv(t, guardLab)
	o.SetLab(`echo '{"on":true,"sites":[],"ips":[],"blocks":[]}'`)
	st := o.App.Store
	st.CreateAccount("budi", "x", []byte("x"), store.RoleViewer, 1)
	st.CreateAccount("siti", "x", []byte("x"), store.RoleViewer, 1)
	o.Stepup()
	if c, b := o.Post("/api/accounts/siti/role", `{"role":"`+manager+`","sites":["demo"]}`); c != 200 {
		t.Fatal(c, b)
	}
	if _, err := st.DB.Exec("UPDATE users SET must_change=0"); err != nil {
		t.Fatal(err)
	}
	posts := map[string]string{"/api/waf/auto": `{"on":false}`, "/api/waf/auto/look": `{}`, "/api/waf/auto/release": `{"ip":"203.0.113.7"}`, "/api/public/emergency": `{"level":"cut"}`,
		"/api/sites/demo/public/auth": `{"on":false}`, "/api/sites/demo/waf/test": `{}`}
	for _, name := range []string{"budi", "siti"} {
		tok, ss := st.NewSession(st.GetUser(name).ID, "full", o.Now())
		page, _ := o.As(tok, ss.CSRF, "GET", "/api/waf", "")
		history, _ := o.As(tok, ss.CSRF, "GET", "/api/waf/events", "")
		if want := map[string]int{"budi": 200, "siti": 403}[name]; page != want || history != want {
			t.Errorf("%s: page %d, history %d", name, page, history)
		}
		for p, body := range posts {
			if c, b := o.As(tok, ss.CSRF, "POST", p, body); c != 403 {
				t.Errorf("%s %s: %d %s", name, p, c, b)
			}
		}
	}
	for _, scope := range []string{"read", "operate", "full"} {
		tok, _ := o.MkToken(scope)
		page, _ := o.Bearer("GET", "/api/waf", "", tok)
		if history, _ := o.Bearer("GET", "/api/waf/events", "", tok); page != 200 || history != 200 {
			t.Errorf("%s: page %d, history %d", scope, page, history)
		}
		for p, body := range posts {
			c, b := o.Bearer("POST", p, body, tok)
			want := scope == "full" && p != "/api/public/emergency" || scope == "operate" && p == "/api/waf/auto/look" // which only reads
			if want != (c == 200 || c == 422) || !want && c != 403 {
				t.Errorf("token %s %s: %d %s", scope, p, c, b)
			}
		}
		if c, _ := o.Bearer("GET", "/api/public/emergency", "", tok); c != 403 {
			t.Errorf("token %s: %d", scope, c)
		}
	}
	if strings.Contains(o.Calls(), "[emergency][cut]") {
		t.Error(o.Calls())
	}
}

func TestTheRightToReadSlowQueriesIsGivenOnlyToPostgreSQL(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	for p, body := range map[string]string{"/api/db/mysql/slow": `{"action":"grant","confirm":"mysql"}`, "/api/db/mariadb/slow": `{"action":"grant","confirm":"mariadb"}`, "/api/db/pgsql/slow": `{"action":"grant","confirm":"x"}`} {
		if c, b := o.Post(p, body); c != 400 {
			t.Errorf("%s: %d %s", p, c, b)
		}
	}
	c, b := o.Post("/api/db/pgsql/slow", `{"action":"grant","confirm":"pgsql"}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if n := strings.Count(o.Calls(), "grant"); n != 1 || !strings.Contains(o.Calls(), "[db][slow][pgsql][grant][--yes]") {
		t.Error(o.Calls())
	}
}

// Anybody can call their browser panel-probe. Only the checks that come from this Mac are left out of the log of a site.
func TestAVisitorCannotHideFromTheLogOfASite(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if err := os.MkdirAll(o.App.LogDir, 0o755); err != nil {
		t.Fatal(err)
	}
	line := func(ip, page string) string {
		return ip + ` - - [30/Dec/2026:10:00:00 +0700] "GET ` + page + ` HTTP/1.1" 200 5 "-" "panel-probe"` + "\n"
	}
	put(t, o.App.LogDir, "demo.log", line("127.0.0.1", "/sendiri")+line("::1", "/sendiri")+line("203.0.113.7", "/orang")+line("127.0.0.11", "/mirip"))
	c, b := o.GetJSON("/api/sites/demo/logs?kind=access")
	if c != 200 || strings.Contains(b, "/sendiri") || !strings.Contains(b, "/orang") || !strings.Contains(b, "/mirip") {
		t.Errorf("%d %s", c, b)
	}
}
