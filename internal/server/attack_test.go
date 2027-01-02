package server_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/traffic"
)

const attackPath, listsPath = "/api/sites/demo/attack", "/api/waf/lists"

type attackAnswer struct {
	Site          string
	Public, On    bool
	Since, Until  int64
	Free          []string
	Asked, Passed *int64
	Down, Held    int64
	Why           string
}

func readAttack(t *testing.T, o interface{ GetJSON(string) (int, string) }, path string) attackAnswer {
	t.Helper()
	c, b := o.GetJSON(path)
	var d attackAnswer
	if err := json.Unmarshal([]byte(b), &d); c != 200 || err != nil {
		t.Fatalf("%s: %d %v %s", path, c, err, b)
	}
	return d
}

// writeLog replaces the log of all sites.
func writeLog(t *testing.T, a *core.App, lines ...string) {
	t.Helper()
	f := traffic.LogFile(a)
	if err := os.MkdirAll(filepath.Dir(f), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(f, []byte(strings.Join(lines, "")), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestTheStateOfASiteUnderAttack(t *testing.T) {
	o := testenv.NewAttackEnv(t)
	now := o.Now().Unix()
	if d := readAttack(t, o, attackPath); d.Site != "demo" || !d.Public || d.On || d.Held != 0 || !slices.Equal(d.Free, []string{"/api"}) || !strings.Contains(o.Calls(), "[public][attack][status][demo][--json]") {
		t.Fatalf("%+v %s", d, o.Calls())
	}
	o.SetFile("attack.json", testenv.AttackStatus(0, testenv.AttackSite("demo", true, now-600, now+3000, 9)))
	line := func(ago time.Duration, host, v string) string {
		return logLine(o.Now().Add(-ago), host, "203.0.113.7", "/", 503, "", v, "")
	}
	writeLog(t, o.App, line(2*time.Hour, "demo.public.invalid", "check"), line(12*time.Minute, "demo.public.invalid", "check"), line(5*time.Minute, "demo.public.invalid", "check"), line(time.Minute, "demo.public.invalid", "check"), line(time.Minute, "api.public.invalid", "check"))
	d := readAttack(t, o, attackPath)
	if !d.On || d.Until != now+3000 || d.Passed == nil || *d.Passed != 9 || d.Held != 100 {
		t.Errorf("only what was held here since it was switched on, 50 for each line: %+v", d)
	}
	// The program does not answer: nothing is made up about it.
	o.SetFile("attack.json", testenv.AttackStatus(now-60, testenv.AttackSite("demo", true, now-600, 0, -1)))
	if d = readAttack(t, o, attackPath); d.Passed != nil || d.Asked != nil || d.Down != now-60 || d.Why != "stuck" || !d.On {
		t.Errorf("%+v", d)
	}
	// nginx ends it by itself, also before the CLI has cleared it.
	o.SetFile("attack.json", testenv.AttackStatus(0, testenv.AttackSite("demo", true, now-600, now, 9)))
	if d = readAttack(t, o, attackPath); d.On {
		t.Errorf("%+v", d)
	}
	o.SetFile("attack.json", `{"down":-5,"why":"<b>","sites":[{"site":"demo","public":true,"on":true,"since":-1,"until":-3,"free":["/ok","javascript:x","/a b"],"asked":-1,"passed":-2},{"site":"../x","on":true}]}`)
	if d = readAttack(t, o, attackPath); d.Down != 0 || d.Why != "" || d.On || d.Since != 0 || d.Until != 0 || d.Passed != nil || !slices.Equal(d.Free, []string{"/ok"}) {
		t.Errorf("%+v", d)
	}
	if d = readAttack(t, o, "/api/sites/api/attack"); d.Site != "api" || d.On || d.Public || d.Free == nil {
		t.Errorf("a site that the CLI says nothing about: %+v", d)
	}
	o.SetFile("attack-fail", "x")
	if c, b := o.GetJSON(attackPath); c != 502 || !strings.Contains(b, "err.traffic.attack_unreadable") {
		t.Errorf("%d %s", c, b)
	}
	if c, _ := o.GetJSON("/api/sites/nope/attack"); c != 404 {
		t.Error(c)
	}
}

func TestSwitchingOnTheModeForASiteUnderAttack(t *testing.T) {
	o := testenv.NewAttackEnv(t)
	valid := []struct{ path, body, call, action, detail string }{
		{"", `{"on":true,"for":"1h"}`, "[public][attack][on][demo][--for][1h]", "public_attack", "1h demo"},
		{"", `{"on":true,"for":"manual"}`, "[public][attack][on][demo][--for][manual]", "public_attack", "manual demo"},
		{"", `{"on":false}`, "[public][attack][off][demo]", "public_attack", "off demo"},
		{"/free", `{"pages":["/api","/webhook/bayar","/api"]}`, "[public][attack][free][demo][--set=/api,/webhook/bayar]", "public_attack_free", "demo /api,/webhook/bayar"},
		{"/free", `{"pages":[]}`, "[public][attack][free][demo][--set=]", "public_attack_free", "demo"},
	}
	for _, c := range valid {
		if code, b := o.Post(attackPath+c.path, c.body); code != 403 || !strings.Contains(b, "err.core.") {
			t.Errorf("without the password: %s %d %s", c.body, code, b)
		}
	}
	o.Stepup()
	for _, c := range valid {
		if code, b := o.Post(attackPath+c.path, c.body); code != 200 || !strings.Contains(o.Calls(), "CALL:"+c.call+" ") {
			t.Errorf("%s: %d %s\n%s", c.body, code, b, o.Calls())
		}
		if _, b := o.GetJSON("/api/audit"); !strings.Contains(b, `"action":"`+c.action+`"`) || !strings.Contains(b, `"detail":"`+c.detail+` -\u003e ok"`) {
			t.Errorf("not in Activity: %s", c.detail)
		}
	}
	o.SetFile("attack-refused", "x")
	if code, b := o.Post(attackPath, `{"on":true,"for":"6h"}`); code != 422 || !strings.Contains(b, "belum terbuka") {
		t.Errorf("%d %s", code, b)
	}
	_, b := o.GetJSON("/api/waf/events?days=7")
	for _, want := range []string{`"kind":"attack","ip":"","cc":"","sites":["demo"],"n":0,"until":0,"why":"1h","user":"admin"`, `"why":"off","user":"admin"`, `"kind":"attack_free"`} {
		if !strings.Contains(b, want) {
			t.Errorf("not in the history: %s\n%s", want, b)
		}
	}
	if strings.Contains(b, `"why":"6h"`) {
		t.Errorf("it was refused: %s", b)
	}
	before, many := o.Calls(), []string{}
	for i := range 51 {
		many = append(many, fmt.Sprintf(`"/a%d"`, i))
	}
	for path, list := range map[string][]string{
		"":      {`{}`, `{"on":true}`, `{"on":true,"for":"2h"}`, `{"on":true,"for":"--for"}`, `{"on":false,"for":"1h"}`, `{"for":"1h"}`, `{"on":"ya"}`, `{"on":true,"for":"1h","x":1}`},
		"/free": {`{}`, `{"pages":["/"]}`, `{"pages":["api"]}`, `{"pages":["/a b"]}`, `{"pages":["/a,/b"]}`, `{"pages":["/a?b"]}`, `{"pages":["/a#b"]}`, `{"pages":["/a*"]}`, `{"pages":["/a\"; x"]}`, `{"pages":["/a$host"]}`, `{"pages":["/a\nb"]}`, `{"pages":["/` + strings.Repeat("a", 200) + `"]}`, `{"pages":[` + strings.Join(many, ",") + `]}`},
	} {
		for _, body := range list {
			if code, b := o.Post(attackPath+path, body); code != 400 {
				t.Errorf("%s %.80s: %d %s", path, body, code, b)
			}
		}
	}
	for path, want := range map[string]int{"/api/sites/home/attack": 400, "/api/sites/nope/attack": 404} {
		if code, _ := o.Post(path, `{"on":true,"for":"1h"}`); code != want {
			t.Errorf("%s: %d", path, code)
		}
	}
	if o.Calls() != before {
		t.Errorf("lab was called: %s", o.Calls()[len(before):])
	}
}

// Somebody whose site is flooded is in a hurry. A backup or an update can hold the lock for half an hour.
func TestSwitchingItOnDoesNotWaitBehindALongAction(t *testing.T) {
	o := testenv.NewAttackEnv(t)
	o.Stepup()
	wait := core.UrgentWait
	core.UrgentWait = 100 * time.Millisecond
	t.Cleanup(func() { core.UrgentWait = wait })
	o.App.Mu.Lock()
	defer o.App.Mu.Unlock()
	for path, body := range map[string]string{attackPath: `{"on":true,"for":"1h"}`, attackPath + "/free": `{"pages":["/api"]}`} {
		if code, b := o.Post(path, body); code != 200 {
			t.Errorf("%s: %d %s", path, code, b)
		}
	}
	c, b := o.Post(listsPath, `{"on":true,"sources":["spamhaus"]}`)
	if c != 202 || o.WaitJob(testenv.JobID(t, b)).Status != "ok" {
		t.Errorf("%d %s", c, b)
	}
}

func TestWhoMaySwitchItOn(t *testing.T) {
	o := testenv.NewAttackEnv(t)
	o.Stepup()
	posts := map[string]string{attackPath: `{"on":false}`, attackPath + "/free": `{"pages":[]}`, listsPath: `{"on":false}`}
	for _, scope := range []string{"read", "operate", "full"} {
		tok, _ := o.MkToken(scope)
		for _, p := range []string{attackPath, listsPath} {
			if c, b := o.Bearer("GET", p, "", tok); c != 200 {
				t.Errorf("%s token, %s: %d %s", scope, p, c, b)
			}
		}
		for p, body := range posts {
			if c, b := o.Bearer("POST", p, body, tok); (c == 200 || c == 202) != (scope == "full") {
				t.Errorf("%s token, %s: %d %s", scope, p, c, b)
			}
		}
	}
	posts[listsPath+"/update"] = `{}`
	for role, reads := range map[string]int{store.RoleViewer: 200, store.RoleOperator: 403} {
		if _, err := o.App.Store.DB.Exec("UPDATE users SET role=?, role_id=1 WHERE name='admin'", role); err != nil {
			t.Fatal(err)
		}
		for _, p := range []string{attackPath, listsPath} {
			if c, b := o.GetJSON(p); c != reads {
				t.Errorf("%s, %s: %d %s", role, p, c, b)
			}
		}
		for p, body := range posts {
			if c, _ := o.Post(p, body); c != 403 {
				t.Errorf("%s changes %s: %d", role, p, c)
			}
		}
	}
	o.App.BG.Wait()
}

func TestTheListsOfKnownBadAddresses(t *testing.T) {
	o := testenv.NewAttackEnv(t)
	c, b := o.GetJSON(listsPath)
	if c != 200 || !strings.Contains(b, `"on":true`) || !strings.Contains(b, `"id":"spamhaus","used":true,"count":1859`) || !strings.Contains(b, `"credit":"(c) contoh"`) || !strings.Contains(b, `"next":1800080000`) {
		t.Fatalf("%d %s", c, b)
	}
	// Whatever the answer looks like, the page gets both sources, and nothing else.
	o.SetFile("lists.json", `{"on":true,"sources":[{"id":"cins","used":true,"count":-4,"error":"gagal token=RAHASIA123"},{"id":"<b>","used":true}]}`)
	if c, b = o.GetJSON(listsPath); c != 200 || strings.Contains(b, "RAHASIA123") || strings.Contains(b, "<b>") || !strings.Contains(b, `"id":"spamhaus","used":false`) || !strings.Contains(b, `"id":"cins","used":true,"count":0`) || strings.Count(b, `"id"`) != 2 {
		t.Errorf("%d %s", c, b)
	}
	o.SetFile("lists-fail", "x")
	if c, b = o.GetJSON(listsPath); c != 502 || !strings.Contains(b, "err.traffic.lists_unreadable") {
		t.Errorf("%d %s", c, b)
	}

	if c, b = o.Post(listsPath, `{"on":true,"sources":["spamhaus"]}`); c != 403 {
		t.Errorf("without the password: %d %s", c, b)
	}
	o.Stepup()
	run := func(path, body string) store.JobRow {
		t.Helper()
		c, b := o.Post(path, body)
		if c != 202 {
			t.Fatalf("%s %s: %d %s", path, body, c, b)
		}
		return o.WaitJob(testenv.JobID(t, b))
	}
	for _, x := range []struct{ path, body, call, title string }{
		{listsPath, `{"on":true,"sources":["cins","spamhaus"]}`, "[waf][lists][set][--on][--sources][spamhaus,cins]", "waf_lists on spamhaus,cins"},
		{listsPath, `{"sources":["cins"]}`, "[waf][lists][set][--sources][cins]", "waf_lists sources cins"},
		{listsPath, `{"on":false}`, "[waf][lists][set][--off]", "waf_lists off"},
		{listsPath + "/update", `{}`, "[waf][lists][update]", "waf_lists_update "},
	} {
		if j := run(x.path, x.body); j.Status != "ok" || j.Action != x.title || !strings.Contains(o.Calls(), "CALL:"+x.call+" ") {
			t.Errorf("%s: %+v\n%s", x.body, j, o.Calls())
		}
	}
	if _, b = o.GetJSON("/api/waf/events?days=7"); !strings.Contains(b, `"kind":"lists","ip":"","cc":"","sites":[],"n":0,"until":0,"why":"on","user":"admin","what":"spamhaus,cins"`) || !strings.Contains(b, `"why":"off"`) || strings.Count(b, `"kind":"lists"`) != 3 {
		t.Errorf("history: %s", b)
	}
	o.SetFile("lists-refused", "x")
	if j := run(listsPath, `{"on":true,"sources":["spamhaus"]}`); j.Status != "gagal" || !strings.Contains(j.Output, "tetap mati") {
		t.Errorf("%+v", j)
	}
	before := o.Calls()
	for _, body := range []string{`{}`, `{"on":true,"sources":[]}`, `{"on":true,"sources":["x"]}`, `{"on":true,"sources":["spamhaus","x"]}`, `{"sources":["--on"]}`, `{"on":"x"}`} {
		if c, b := o.Post(listsPath, body); c != 400 {
			t.Errorf("%s: %d %s", body, c, b)
		}
	}
	if o.Calls() != before {
		t.Errorf("lab was called: %s", o.Calls()[len(before):])
	}
}

// What was held back is neither a visit nor something that the WAF refused, and a refusal because of a list is no sign of an attack.
func TestWhatTheStatisticsMakeOfBoth(t *testing.T) {
	o := testenv.NewAttackEnv(t)
	lines, now := []string{}, o.Now()
	for i := range 40 {
		lines = append(lines, logLine(now.Add(-time.Minute), "demo.public.invalid", "203.0.113.7", fmt.Sprintf("/.env%d", i), 503, "secret", "check", ""),
			logLine(now.Add(-time.Minute), "demo.public.invalid", "198.51.100.9", fmt.Sprintf("/.git%d", i), 403, "secret", "list", ""))
	}
	lines = append(lines, logLine(now, "demo.public.invalid", "203.0.113.8", "/", 200, "", "", ""))
	writeLog(t, o.App, lines...)
	var d struct {
		Held    int64
		By_rule []struct {
			Name          string
			Stopped, Seen int64
		}
		Recent []struct {
			IP, Rule, Verdict string
			N                 int64
		}
		Visitors []struct {
			IP   string
			N    int64
			List bool
		}
	}
	c, b := o.GetJSON("/api/waf?days=1")
	if c != 200 || json.Unmarshal([]byte(b), &d) != nil {
		t.Fatalf("%d %s", c, b)
	}
	if d.Held != 2000 || len(d.By_rule) != 1 || d.By_rule[0].Name != "list" || d.By_rule[0].Stopped != 40 || d.By_rule[0].Seen != 0 || len(d.Recent) != 1 || d.Recent[0].Rule != "list" {
		t.Errorf("%+v", d)
	}
	seen := map[string]string{}
	for _, v := range d.Visitors {
		seen[v.IP] = fmt.Sprint(v.N, v.List)
	}
	if seen["203.0.113.7"] != "2000 false" || seen["198.51.100.9"] != "40 true" || seen["203.0.113.8"] != "1 false" {
		t.Errorf("%+v", seen)
	}
	// The report of the site: one visit.
	if _, b = o.GetJSON("/api/sites/demo/traffic?days=1"); !strings.Contains(b, `"requests":1,"views":`) || !strings.Contains(b, `"visitors":1,`) || !strings.Contains(b, `"blocked":40,`) || strings.Contains(b, `"rule":"check"`) || !strings.Contains(b, `"rule":"list"`) {
		t.Errorf("%s", b)
	}
	// Once the lists are off, nobody is refused because of them.
	o.SetFile("lists.json", strings.Replace(testenv.ListsStatus, `"on":true`, `"on":false`, 1))
	o.GetJSON(listsPath)
	if _, b = o.GetJSON("/api/waf?days=1"); strings.Contains(b, `"list":true`) {
		t.Error(b)
	}
	o.Stepup()
	if c, b = o.Post("/api/traffic/clear", `{"site":"demo"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if _, b = o.GetJSON("/api/waf?days=1"); !strings.Contains(b, `"held":0`) {
		t.Errorf("deleted with the rest: %s", b)
	}
}

// The check page shows the number of the request too, and somebody who is stuck there reads it out to the owner.
func TestTheNumberOnTheCheckPageLeadsToItsReason(t *testing.T) {
	o := testenv.NewAttackEnv(t)
	line := func(id, v string) string {
		return strings.Replace(logLine(o.Now(), "demo.public.invalid", "203.0.113.7", "/", 503, "", v, ""), "}\n", `,"i":"`+id+"\"}\n", 1)
	}
	writeLog(t, o.App, line("7f3a91c0", "check"), line("7f3a91c1", "list"), line("7f3a91c2", ""))
	for id, want := range map[string]string{"7f3a91c0": `"rule":"check"`, "7f3a91c1": `"rule":"list"`, "7f3a91c2": `"rule":""`} {
		if c, b := o.GetJSON("/api/waf/request?id=" + id); c != 200 || !strings.Contains(b, want) {
			t.Errorf("%s: %d %s", id, c, b)
		}
	}
}

// ---------- in the background ----------

func TestASiteUnderAttackIsFollowed(t *testing.T) {
	o := testenv.NewAttackEnv(t)
	n := func(what string) int { return strings.Count(o.Calls(), what) }
	tick := func(times int) {
		for range times {
			traffic.BodyTick(o.App, o.Now())
			traffic.AttackTick(o.App, o.Now())
			o.Advance(5 * time.Second)
		}
	}
	const asked, tidied, healed = "[public][attack][status]", "[public][attack][_tidy]", "[waf][body][_heal]"
	tick(240) // twenty minutes
	if n(asked) != 1 {
		t.Errorf("nobody is under attack, and it was asked %d times", n(asked))
	}
	// Somebody switches it on for an hour.
	from := o.Now().Unix()
	on := func(down int64) string {
		return testenv.AttackStatus(down, testenv.AttackSite("demo", true, from, from+3600, 3), testenv.AttackSite("api", false, 0, 0, 0))
	}
	o.SetFile("attack.json", on(0))
	o.SetFile("attack-tidied.json", testenv.AttackStatus(0, testenv.AttackSite("demo", false, 0, 0, 0)))
	o.UnderAttack(true)
	o.App.MutGen.Add(1)
	tick(240)
	if k := n(asked); k < 20 || k > 24 || n(tidied) != 0 || n(healed) != 0 {
		t.Errorf("once a minute while it is on: %d, %d, %d", k, n(tidied), n(healed))
	}
	// The hour is over. The program is no longer used, as far as `waf body status` knows.
	o.UnderAttack(false)
	tick(490)
	if n(tidied) != 1 {
		t.Errorf("cleared %d times", n(tidied))
	}
	before := n(asked)
	tick(240)
	if n(asked) != before {
		t.Errorf("asked %d times after the end", n(asked)-before)
	}
}

func TestWhatRanOutIsClearedLaterWhenThatFails(t *testing.T) {
	o := testenv.NewAttackEnv(t)
	now := o.Now().Unix()
	o.SetFile("attack.json", testenv.AttackStatus(0, testenv.AttackSite("demo", true, now-3600, now-5, 0))) // it ran out while the panel was off
	o.SetFile("attack-tidied.json", testenv.AttackStatus(0))
	o.SetFile("tidy-fail", "x")
	o.App.Mu.Lock() // a long action does not stop it
	for range 24 {
		traffic.AttackTick(o.App, o.Now())
		o.Advance(5 * time.Second)
	}
	if k := strings.Count(o.Calls(), "[_tidy]"); k != 1 {
		t.Errorf("tried %d times within two minutes", k)
	}
	o.App.Mu.Unlock()
	o.SetFile("tidy-fail", "")
	o.Advance(5 * time.Minute)
	traffic.AttackTick(o.App, o.Now())
	traffic.AttackTick(o.App, o.Now())
	if k := strings.Count(o.Calls(), "[_tidy]"); k != 2 {
		t.Errorf("tried %d times", k)
	}
}

func attackAlerts(o interface{ Advance(time.Duration) }, a *core.App) string {
	o.Advance(overview.AlertsTTL + time.Second)
	list, _ := overview.CurrentAlerts(a)
	out := []string{}
	for _, x := range list {
		if strings.HasPrefix(x.ID, "attack-") || strings.HasPrefix(x.ID, "guard_") {
			out = append(out, x.ID+"/"+x.Level+"/"+x.Code+"/"+x.Link)
		}
	}
	return strings.Join(out, " ")
}

// The program that signs the passes is started again like the one for forms, which it is, also when no site has its forms checked.
func TestTheProgramOfASiteUnderAttackIsLookedAfter(t *testing.T) {
	o := testenv.NewAttackEnv(t)
	from := o.Now().Unix()
	status := func(down int64) string {
		return testenv.AttackStatus(down, testenv.AttackSite("demo", true, from, 0, -1))
	}
	tick := func(times int) {
		for range times {
			traffic.BodyTick(o.App, o.Now())
			traffic.AttackTick(o.App, o.Now())
			o.Advance(5 * time.Second)
		}
	}
	healed := func() int { return strings.Count(o.Calls(), "[waf][body][_heal]") }
	o.SetFile("attack.json", status(0))
	o.UnderAttack(true)
	tick(6)
	if got := attackAlerts(o, o.App); got != "" || healed() != 0 {
		t.Fatalf("%q %d", got, healed())
	}
	o.SetFile("body-status.json", `{"running":false,"why":"stuck","attack":true,"sites":[]}`)
	o.SetFile("attack.json", status(from+30))
	tick(24)
	if healed() != 1 {
		t.Errorf("started %d times", healed())
	}
	if got := attackAlerts(o, o.App); got != "guard_check/bad/guard.check/#/waf" {
		t.Errorf("and nothing about forms, which nobody has checked: %q", got)
	}
	// It is back, by itself. nginx still does without it until it is told.
	o.UnderAttack(true)
	o.SetFile("attack-healed.json", status(0))
	tick(24)
	if got := attackAlerts(o, o.App); got != "" || healed() != 2 {
		t.Errorf("%q, %d times", got, healed())
	}
	// On for more than a day.
	o.Advance(25 * time.Hour)
	tick(1)
	if got := attackAlerts(o, o.App); got != "attack-demo/warn/guard.long/#/website/demo/publik/diserang" {
		t.Errorf("%q", got)
	}
	o.SetFile("attack-fail", "x") // what is not known does not make it go away
	o.App.MutGen.Add(1)
	tick(1)
	if got := attackAlerts(o, o.App); !strings.HasPrefix(got, "attack-demo/") {
		t.Errorf("%q", got)
	}
	o.SetFile("attack-fail", "")
	o.SetFile("attack.json", testenv.AttackStatus(from+30, testenv.AttackSite("demo", false, 0, 0, 0)))
	o.UnderAttack(false)
	o.App.MutGen.Add(1)
	tick(1)
	if got := attackAlerts(o, o.App); got != "" {
		t.Errorf("switched off: %q", got)
	}
}

func TestListsAreRenewedWithoutHoldingUpTheOwner(t *testing.T) {
	o := testenv.NewAttackEnv(t)
	o.App.Mu.Lock() // and the owner does not hold it up either
	for range 120 {
		traffic.ListsTick(o.App, o.Now())
		o.Advance(time.Minute)
	}
	o.App.Mu.Unlock()
	if k := strings.Count(o.Calls(), "[waf][lists][update][--due]"); k != 4 {
		t.Errorf("asked %d times in two hours", k)
	}
	set := func(old, now string) {
		o.SetFile("lists.json", strings.Replace(testenv.ListsStatus, old, now, 1))
		o.Advance(30 * time.Minute)
		traffic.ListsTick(o.App, o.Now())
	}
	if got := attackAlerts(o, o.App); got != "" {
		t.Error(got)
	}
	set(`"stale":false`, `"stale":true`)
	if got := attackAlerts(o, o.App); got != "guard_lists_old/warn/guard.listsOld/#/waf/blokir" {
		t.Error(got)
	}
	o.SetFile("lists-fail", "x")
	o.Advance(30 * time.Minute)
	traffic.ListsTick(o.App, o.Now())
	if got := attackAlerts(o, o.App); !strings.HasPrefix(got, "guard_lists_old/") {
		t.Errorf("nothing is known now, so what was known stays: %q", got)
	}
	o.SetFile("lists-fail", "")
	set(`"stale":false,"dropped":false`, `"stale":true,"dropped":true`)
	if got := attackAlerts(o, o.App); got != "guard_lists_gone/warn/guard.listsGone/#/waf/blokir" {
		t.Error(got)
	}
	o.SetFile("lists.json", strings.Replace(strings.Replace(testenv.ListsStatus, `"stale":false,"dropped":false`, `"stale":true,"dropped":true`, 1), `"on":true`, `"on":false`, 1))
	o.Cookie, o.Csrf, _ = o.Login(o.Code(0)) // hours have passed
	o.GetJSON(listsPath)                     // the owner has switched them off, and the page shows it
	if got := attackAlerts(o, o.App); got != "" {
		t.Error(got)
	}
}
