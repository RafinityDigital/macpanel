package server_test

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/traffic"
)

type bodyAnswer struct {
	Running bool
	Why     string
	Site    struct {
		Mode   string
		Chosen bool
		Public bool
		Logged int64
		Allow  []struct {
			Rule        int
			Page, Field string
		}
	}
	Found []struct {
		Page, Allow, Field, Kind, Result string
		Rules                            []int
		N, Last                          int64
	}
	Skipped map[string]int64
	Sites   []struct {
		Site, Mode     string
		Would, Blocked int
		Logged         int64
	}
	Counts struct{ Checked int64 }
	Read   bool
	More   bool
}

func readBody(t *testing.T, o interface{ GetJSON(string) (int, string) }, path string) bodyAnswer {
	t.Helper()
	c, b := o.GetJSON(path)
	var d bodyAnswer
	if err := json.Unmarshal([]byte(b), &d); c != 200 || err != nil {
		t.Fatalf("%s: %d %v %s", path, c, err, b)
	}
	return d
}

const oneBody, allBody = "/api/sites/demo/waf/body", "/api/waf/body"

func TestTheFormsOfOneSiteAndOfAll(t *testing.T) {
	o := testenv.NewBodyEnv(t)
	d := readBody(t, o, oneBody)
	if !d.Running || d.Site.Mode != "log" || d.Site.Chosen || !d.Site.Public || len(d.Site.Allow) != 2 || len(d.Found) != 1 || d.Skipped["big"] != 1 {
		t.Fatalf("%+v", d)
	}
	if g := d.Found[0]; g.Page != "/tulisan/*/simpan" || g.Allow != "/tulisan/*" || g.Field != "isi" || g.Kind != "xss" || g.Result != "would" || g.N != 2 || g.Last != 1799999000 || fmt.Sprint(g.Rules) != "[941100 941160]" {
		t.Errorf("%+v", g)
	}
	if !strings.Contains(o.Calls(), "[waf][body][status][--json]") || !strings.Contains(o.Calls(), "[waf][body][found][--json][--limit][5000][demo]") {
		t.Error(o.Calls())
	}
	d = readBody(t, o, allBody)
	if len(d.Sites) != 2 || d.Sites[0].Would != 1 || d.Sites[0].Blocked != 0 || d.Sites[1].Mode != "block" || d.Sites[1].Blocked != 1 || d.Counts.Checked != 120 || !d.Read {
		t.Errorf("%+v", d)
	}

	// What the program wrote down is not passed on as it is: no address of a visitor, and nothing that has no place in the answer.
	o.SetFile("body-found.json", `{"rows":[{"t":1,"h":"demo","ip":"203.0.113.7","u":"/a?q=RAHASIA","v":"would","n":5,"isi":"RAHASIA","r":[{"id":1,"k":"sqli","f":["q"],"s":5,"data":"RAHASIA"}]},{"t":1,"h":"api","u":"/b","v":"would","n":5,"r":[{"id":1,"k":"sqli","f":["q"],"s":5}]},"rusak",{"t":"x","h":"demo","u":"bukan-alamat"}],"more":true}`)
	for _, p := range []string{oneBody, allBody} {
		if _, b := o.GetJSON(p); strings.Contains(b, "RAHASIA") || strings.Contains(b, "203.0.113") {
			t.Errorf("%s: %s", p, b)
		}
	}
	if d = readBody(t, o, oneBody); len(d.Found) != 1 || !d.More {
		t.Errorf("only the rows of this site: %+v", d)
	}

	// The list cannot be read, but the setting can.
	o.SetFile("found-fail", "x")
	if _, b := o.GetJSON(oneBody); !strings.Contains(b, `"found":null`) || !strings.Contains(b, `"mode":"log"`) {
		t.Error(b)
	}
	if d = readBody(t, o, allBody); d.Read || len(d.Sites) != 2 {
		t.Errorf("%+v", d)
	}
	o.SetFile("body-fail", "x")
	for _, p := range []string{oneBody, allBody} {
		if c, b := o.GetJSON(p); c != 502 || !strings.Contains(b, "err.traffic.body_unreadable") {
			t.Errorf("%s: %d %s", p, c, b)
		}
	}
	for p, want := range map[string]int{"/api/sites/nope/waf/body": 404, "/api/sites/..%2fx/waf/body": 400} {
		if c, _ := o.GetJSON(p); c != want {
			t.Errorf("%s: %d", p, c)
		}
	}
}

func TestStrangeAnswersAboutFormsAreNotTakenForAProtection(t *testing.T) {
	o := testenv.NewBodyEnv(t)
	o.SetFile("body-status.json", `{"running":false,"why":"<b>","limit":-5,"rules":"4 <script>","sites":[{"site":"demo","mode":"BLOCK!","public":true,"allow":[{"rule":-1,"page":"/a"},{"rule":1,"page":"b"},{"rule":1,"page":"/ok","field":"x y"},{"rule":1,"page":"/ok","field":"x"}]},{"site":"../x","mode":"block","public":true}]}`)
	d := readBody(t, o, oneBody)
	if d.Why != "stopped" || d.Site.Mode != "off" || len(d.Site.Allow) != 1 {
		t.Errorf("%+v", d)
	}
	if c, b := o.GetJSON(allBody); c != 200 || strings.Contains(b, "script") || strings.Contains(b, "../x") || !strings.Contains(b, `"limit":0`) {
		t.Errorf("%d %s", c, b)
	}
	// A site that the CLI does not know about, for example one of the system, is not open.
	if c, b := o.GetJSON("/api/sites/home/waf/body"); c != 200 || !strings.Contains(b, `"public":false`) || !strings.Contains(b, `"allow":[]`) {
		t.Errorf("%d %s", c, b)
	}
}

func TestChangingHowFormsAreChecked(t *testing.T) {
	o := testenv.NewBodyEnv(t)
	valid := []struct{ path, body, call, action, detail string }{
		{"", `{"mode":"block"}`, "[waf][body][set][demo][block]", "waf_body", "block demo"},
		{"", `{"mode":"log"}`, "[waf][body][set][demo][log]", "waf_body", "log demo"},
		{"", `{"mode":"off"}`, "[waf][body][set][demo][off]", "waf_body", "off demo"},
		{"/allow", `{"rule":941100,"page":"/tulisan/*","field":"data[isi]"}`, "[waf][body][allow][demo][--page=/tulisan/*][--rule][941100][--field=data[isi]]", "waf_body_allow", "demo /tulisan/* rule=941100 field=data[isi]"},
		{"/allow", `{"rule":920420,"page":"/xmlrpc.php","field":""}`, "[waf][body][allow][demo][--page=/xmlrpc.php][--rule][920420]", "waf_body_allow", "demo /xmlrpc.php rule=920420"},
		{"/allow", `{"rule":0,"page":"/hook/bayar"}`, "[waf][body][allow][demo][--page=/hook/bayar]", "waf_body_allow", "demo /hook/bayar"},
		{"/revoke", `{"rule":941100,"page":"/admin/halaman","field":"x-y"}`, "[waf][body][revoke][demo][--page=/admin/halaman][--rule][941100][--field=x-y]", "waf_body_revoke", "demo /admin/halaman rule=941100 field=x-y"},
	}
	for _, c := range valid {
		if code, b := o.Post(oneBody+c.path, c.body); code != 403 || !strings.Contains(b, "err.core.") {
			t.Errorf("without the password: %s %d %s", c.body, code, b)
		}
	}
	if strings.Contains(o.Calls(), "[waf][body]") {
		t.Fatal(o.Calls())
	}
	o.Stepup()
	for _, c := range valid {
		if code, b := o.Post(oneBody+c.path, c.body); code != 200 || !strings.Contains(o.Calls(), "CALL:"+c.call+" ") {
			t.Errorf("%s: %d %s\n%s", c.body, code, b, o.Calls())
		}
		if _, b := o.GetJSON("/api/audit"); !strings.Contains(b, `"action":"`+c.action+`"`) || !strings.Contains(b, `"detail":"`+c.detail+` -\u003e ok"`) {
			t.Errorf("not in Activity: %s", c.detail)
		}
	}
	_, b := o.GetJSON("/api/waf/events?days=7")
	for _, want := range []string{`"kind":"body","ip":"","cc":"","sites":["demo"],"n":0,"until":0,"why":"block","user":"admin"`, `"kind":"body_allow","ip":"","cc":"","sites":["demo"],"n":0,"until":0,"why":"","user":"admin","what":"/hook/bayar"`, `"kind":"body_revoke"`} {
		if !strings.Contains(b, want) {
			t.Errorf("not in the history: %s\n%s", want, b)
		}
	}
	o.SetFile("set-fail", "x")
	if code, b := o.Post(oneBody, `{"mode":"block"}`); code != 422 || !strings.Contains(b, "nginx menolak") {
		t.Errorf("%d %s", code, b)
	}
	before := o.Calls()
	for path, list := range map[string][]string{
		"":        {`{}`, `{"mode":""}`, `{"mode":"BLOCK"}`, `{"mode":"on"}`, `{"mode":1}`, `{"mode":"log","x":1}`},
		"/allow":  {`{}`, `{"page":"/a"}`, `{"rule":0,"page":"/a","field":"isi"}`, `{"rule":-1,"page":"/a"}`, `{"rule":10000000,"page":"/a"}`, `{"rule":1}`, `{"rule":1,"page":"a"}`, `{"rule":1,"page":"/*/a"}`, `{"rule":1,"page":"/a?b"}`, `{"rule":1,"page":"/a\nb"}`, `{"rule":1,"page":"/a\"; x"}`, `{"rule":1,"page":"/a","field":"a b"}`, `{"rule":1,"page":"/a","field":"?"}`, `{"rule":1,"page":"/a","field":"-x"}`, `{"rule":"1","page":"/a"}`},
		"/revoke": {`{}`, `{"page":"/a"}`, `{"rule":1,"page":"/a","field":"--x y"}`},
	} {
		for _, body := range list {
			if code, b := o.Post(oneBody+path, body); code != 400 {
				t.Errorf("%s %s: %d %s", path, body, code, b)
			}
		}
	}
	for path, want := range map[string]int{"/api/sites/home/waf/body": 400, "/api/sites/nope/waf/body": 404} {
		if code, _ := o.Post(path, `{"mode":"block"}`); code != want {
			t.Errorf("%s: %d", path, code)
		}
	}
	if o.Calls() != before {
		t.Errorf("lab was called: %s", o.Calls()[len(before):])
	}
}

// Everybody who may read the WAF page may read this; only an admin, or a token with all rights, changes it. An operator has neither.
func TestWhoMayChangeHowFormsAreChecked(t *testing.T) {
	o := testenv.NewBodyEnv(t)
	o.Stepup()
	posts := map[string]string{"": `{"mode":"off"}`, "/allow": `{"rule":0,"page":"/a"}`, "/revoke": `{"rule":1,"page":"/a"}`}
	for _, scope := range []string{"read", "operate", "full"} {
		tok, _ := o.MkToken(scope)
		for _, p := range []string{oneBody, allBody} {
			if c, b := o.Bearer("GET", p, "", tok); c != 200 {
				t.Errorf("%s token, %s: %d %s", scope, p, c, b)
			}
		}
		for p, body := range posts {
			if c, b := o.Bearer("POST", oneBody+p, body, tok); (c == 200) != (scope == "full") {
				t.Errorf("%s token, %s: %d %s", scope, p, c, b)
			}
		}
	}
	for role, reads := range map[string]int{store.RoleViewer: 200, store.RoleOperator: 403} {
		if _, err := o.App.Store.DB.Exec("UPDATE users SET role=?, role_id=1 WHERE name='admin'", role); err != nil {
			t.Fatal(err)
		}
		for _, p := range []string{oneBody, allBody} {
			if c, b := o.GetJSON(p); c != reads {
				t.Errorf("%s, %s: %d %s", role, p, c, b)
			}
		}
		for p, body := range posts {
			if c, _ := o.Post(oneBody+p, body); c != 403 {
				t.Errorf("%s changes %q: %d", role, p, c)
			}
		}
	}
}

// ---------- in the background ----------

func count(calls, what string) int { return strings.Count(calls, "[waf][body]["+what+"]") }

func TestNobodyIsAskedOftenWhileNoSiteUsesIt(t *testing.T) {
	o := testenv.NewBodyEnv(t)
	o.SetFile("body-status.json", `{"running":false,"why":"unused","sites":[{"site":"demo","mode":"off","public":true},{"site":"api","mode":"log","public":false}]}`)
	for range 40 { // ten minutes
		traffic.BodyTick(o.App, o.Now())
		o.Advance(15 * time.Second)
	}
	if n := count(o.Calls(), "status"); n != 2 || count(o.Calls(), "_heal") != 0 {
		t.Errorf("asked %d times", n)
	}
	// A site that is opened from the panel is seen at once.
	o.SetFile("body-status.json", testenv.BodyStatus)
	o.App.MutGen.Add(1)
	traffic.BodyTick(o.App, o.Now())
	o.Advance(15 * time.Second)
	traffic.BodyTick(o.App, o.Now())
	if n := count(o.Calls(), "status"); n != 4 {
		t.Errorf("asked %d times", n)
	}
	// An older CLI does not know the command, and that is no fault of a site.
	old := testenv.NewOpsEnv(t, "")
	for range 10 {
		traffic.BodyTick(old.App, old.Now())
		old.Advance(5 * time.Minute)
	}
	if down, _, _ := traffic.BodyDown(old.App); down || count(old.Calls(), "_heal") != 0 {
		t.Error("nothing uses it")
	}
}

func bodyAlert(o interface{ Advance(time.Duration) }, a *core.App) overview.Alert {
	o.Advance(overview.AlertsTTL + time.Second)
	l, _ := overview.CurrentAlerts(a)
	for _, x := range l {
		if x.ID == "guard_body" {
			return x
		}
	}
	return overview.Alert{}
}

func TestAProgramThatDoesNotAnswerIsStartedAgainAndThenTold(t *testing.T) {
	o := testenv.NewBodyEnv(t)
	tick := func(n int) {
		for range n {
			traffic.BodyTick(o.App, o.Now())
			o.Advance(15 * time.Second)
		}
	}
	down := strings.Replace(testenv.BodyStatus, `"running":true,"why":""`, `"running":false,"why":"stuck"`, 1)
	tick(2)
	o.SetFile("body-status.json", down)
	tick(1)
	if count(o.Calls(), "_heal") != 0 {
		t.Error("one look is not enough: it may be starting")
	}
	o.SetFile("body-healed.json", testenv.BodyStatus)
	tick(1)
	if count(o.Calls(), "_heal") != 1 || bodyAlert(o, o.App).ID != "" {
		t.Errorf("it works again, so there is nothing to tell: %+v", bodyAlert(o, o.App))
	}

	o.SetFile("body-healed.json", "")
	o.Advance(5 * time.Minute)
	o.SetFile("body-status.json", down)
	tick(2)
	a := bodyAlert(o, o.App)
	if count(o.Calls(), "_heal") != 2 || a.Level != "bad" || a.Code != "guard.bodyBlock" || a.Args["n"] != 1 || a.Link != "#/waf/situs" || !strings.Contains(a.Detail, "tetap terbuka") || !strings.Contains(a.Detail, "tanpa diperiksa") {
		t.Errorf("%d %+v", count(o.Calls(), "_heal"), a)
	}
	tick(8)
	if n := count(o.Calls(), "_heal"); n != 2 {
		t.Errorf("tried %d times within minutes", n)
	}
	o.Advance(5 * time.Minute)
	tick(1)
	if n := count(o.Calls(), "_heal"); n != 3 {
		t.Errorf("tried again later: %d", n)
	}
	o.SetFile("body-fail", "x") // not even the CLI answers: that is not a recovery
	tick(2)
	if bodyAlert(o, o.App).Code != "guard.bodyBlock" {
		t.Error("the alert is gone although nothing is known")
	}
	o.SetFile("body-fail", "")
	o.SetFile("body-status.json", testenv.BodyStatus)
	tick(1)
	if a := bodyAlert(o, o.App); a.ID != "" {
		t.Errorf("it answers again: %+v", a)
	}

	// Nobody counts on it to refuse anything, so it is less urgent. A panel without the program cannot be helped by starting it.
	tries := count(o.Calls(), "_heal")
	o.SetFile("body-status.json", strings.Replace(strings.Replace(down, `"mode":"block"`, `"mode":"log"`, 1), "stuck", "missing", 1))
	o.Advance(10 * time.Minute)
	tick(3)
	if a := bodyAlert(o, o.App); a.Level != "warn" || a.Code != "guard.body" || count(o.Calls(), "_heal") != tries {
		t.Errorf("%+v", a)
	}
	// The last site is closed.
	o.SetFile("body-status.json", `{"running":false,"why":"unused","sites":[{"site":"demo","mode":"log","public":false}]}`)
	tick(1)
	if a := bodyAlert(o, o.App); a.ID != "" {
		t.Errorf("no site uses it: %+v", a)
	}
}

func TestALongActionIsNotDisturbedByTheWatch(t *testing.T) {
	o := testenv.NewBodyEnv(t)
	o.App.Mu.Lock()
	traffic.BodyTick(o.App, o.Now())
	o.SetFile("body-status.json", strings.Replace(testenv.BodyStatus, `"running":true`, `"running":false`, 1))
	for range 4 {
		o.Advance(15 * time.Second)
		traffic.BodyTick(o.App, o.Now())
	}
	if _, _, known := traffic.BodyDown(o.App); known || count(o.Calls(), "_heal") != 0 {
		t.Errorf("an update may be starting it again: %s", o.Calls())
	}
	o.App.Mu.Unlock()
	o.SetFile("body-status.json", testenv.BodyStatus)
	o.Advance(15 * time.Second)
	traffic.BodyTick(o.App, o.Now())
	if _, _, known := traffic.BodyDown(o.App); !known {
		t.Error("nobody looked after it")
	}
}

// "Nothing was found for a week" is what the owner goes by, so only time that was really checked counts.
func TestHowLongFormsWereChecked(t *testing.T) {
	o := testenv.NewBodyEnv(t)
	o.Stepup()
	tok, _ := o.MkToken("read") // a session does not last for a night
	ask := func(path string) bodyAnswer {
		_, b := o.Bearer("GET", path, "", tok)
		var d bodyAnswer
		if err := json.Unmarshal([]byte(b), &d); err != nil {
			t.Fatal(err)
		}
		return d
	}
	logged := func() string {
		out := []string{}
		for _, s := range ask(allBody).Sites {
			out = append(out, fmt.Sprintf("%s=%d", s.Site, (s.Logged+30)/60))
		}
		return strings.Join(out, " ")
	}
	watch := func(d time.Duration) {
		for end := o.Now().Add(d); o.Now().Before(end); {
			traffic.BodyTick(o.App, o.Now())
			o.Advance(15 * time.Second)
		}
		traffic.BodyTick(o.App, o.Now())
	}
	set := func(old, now string) { o.SetFile("body-status.json", strings.Replace(testenv.BodyStatus, old, now, 1)) }
	watch(20 * time.Minute)
	if got := logged(); got != "demo=20 api=20" {
		t.Fatal(got)
	}
	if got := ask(oneBody).Site.Logged; got != 1200 {
		t.Errorf("%d", got)
	}
	o.Advance(8 * time.Hour) // the Mac slept
	watch(10 * time.Minute)
	if got := logged(); got != "demo=30 api=30" {
		t.Errorf("the night counts: %s", got)
	}
	set(`"running":true`, `"running":false`)
	watch(10 * time.Minute)
	set("", "")
	watch(10 * time.Minute)
	if got := logged(); got != "demo=40 api=40" {
		t.Errorf("the time without the program counts: %s", got)
	}
	set(`"public":true`, `"public":false`) // demo is closed for a while
	watch(10 * time.Minute)
	set("", "")
	watch(10 * time.Minute)
	if got := logged(); got != "demo=50 api=60" {
		t.Errorf("closed and opened again: %s", got)
	}
	set(`"mode":"log"`, `"mode":"block"`)
	if got := logged(); got != "demo=0 api=60" {
		t.Errorf("another mode starts anew: %s", got)
	}
	watch(10 * time.Minute)
	if got := logged(); got != "demo=10 api=70" {
		t.Error(got)
	}
	// The panel starts again: what was saved is still there.
	if v := o.App.Store.Setting("body_age", ""); !strings.Contains(v, `"api":{"mode":"block","secs":4`) && !strings.Contains(v, `"api":{"mode":"block","secs":3`) {
		t.Error(v)
	}
}
