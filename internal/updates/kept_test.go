package updates_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/updates"
	"github.com/RafinityDigital/macpanel/internal/version"
)

type page struct {
	Updates []struct {
		Name    string
		To      string
		Changed bool
	}
	Items []struct {
		Name, Version string
		Outdated      bool
	}
	Autoremove, Pins, Errors []string
	Checked                  int64
	Checking, Failed         bool
}

func (p page) names() string {
	out := []string{}
	for _, u := range p.Updates {
		n := u.Name
		if u.Changed {
			n += "?"
		}
		out = append(out, n)
	}
	for _, i := range p.Items {
		out = append(out, i.Name)
	}
	return strings.Join(out, " ")
}

// slowLab is a Mac whose lab answers with the content of files, only while the gate is open.
type slowLab struct {
	t        *testing.T
	home     string
	get      func(path string) (int, string)
	post     func(path, body string) (int, string)
	wait     func()
	advance  func(time.Duration)
	stepup   func()
	callsLog string
}

func newSlowLab(t *testing.T) *slowLab {
	t.Helper()
	o := testenv.NewOpsEnv(t, "")
	l := &slowLab{t: t, home: o.Home, get: o.GetJSON, post: o.Post, wait: o.App.BG.Wait, advance: o.Advance, stepup: o.Stepup, callsLog: filepath.Join(o.Home, "log")}
	// The answer is read before the gate, like a check that has seen the old packages and is still busy.
	o.SetLab(`cd ` + o.Home + `
echo "$1 $2 $3" >> log
case "$1 $2" in
"update check"|"update inventory")
  out=$(cat "$2"); code=$(cat code 2>/dev/null || echo 0)
  while [ -e closed ]; do sleep 0.01; done
  printf '%s' "$out"; exit "$code";;
*) sh job; exit $?;;
esac
`)
	l.put("job", "")
	old := updates.BrewOpt
	updates.BrewOpt = filepath.Join(o.Home, "opt")
	t.Cleanup(func() { l.open(); l.wait(); updates.BrewOpt = old })
	return l
}

func (l *slowLab) put(name, body string) {
	l.t.Helper()
	if err := os.WriteFile(filepath.Join(l.home, name), []byte(body), 0o600); err != nil {
		l.t.Fatal(err)
	}
}
func (l *slowLab) open()  { _ = os.Remove(filepath.Join(l.home, "closed")) }
func (l *slowLab) close() { l.put("closed", "") }

// expire makes the list older than CheckTTL, in two steps: half an hour without a click would end the session.
func (l *slowLab) expire() {
	for range 2 {
		l.advance(updates.CheckTTL/2 + time.Second)
		l.get("/api/me")
	}
}

func (l *slowLab) calls(what string) int {
	b, _ := os.ReadFile(l.callsLog)
	return strings.Count(string(b), what)
}

func (l *slowLab) waitCalls(what string, n int) {
	l.t.Helper()
	for range 500 {
		if l.calls(what) >= n {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	l.t.Fatalf("%q was not called %d times", what, n)
}

func (l *slowLab) read(path string) page {
	l.t.Helper()
	var p page
	if c, b := l.get(path); c != 200 || json.Unmarshal([]byte(b), &p) != nil {
		l.t.Fatalf("%s: %d %s", path, c, b)
	}
	return p
}

// job runs an action to its end. script is what lab does meanwhile.
func (l *slowLab) job(path, body, script string) {
	l.t.Helper()
	l.put("job", script)
	l.advance(store.StepupTTL + time.Second) // the last password check has expired
	l.stepup()
	if c, b := l.post(path, body); c != 202 {
		l.t.Fatalf("%s: %d %s", path, c, b)
	}
	for range 500 {
		if _, b := l.get("/api/jobs/active"); !strings.Contains(b, `"action"`) {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	l.t.Fatal("the job does not end")
}

func (l *slowLab) use(formula, version string) {
	l.t.Helper()
	link := filepath.Join(updates.BrewOpt, formula)
	_ = os.MkdirAll(updates.BrewOpt, 0o755)
	_ = os.Remove(link)
	if err := os.Symlink("../Cellar/"+formula+"/"+version, link); err != nil {
		l.t.Fatal(err)
	}
}

func rows(errs string, targets ...string) string {
	out := []string{}
	for _, t := range targets {
		src, kind := "homebrew", "tool"
		if s, _, ok := strings.Cut(t, ":"); ok {
			src, kind = s, "app"
		}
		if strings.HasPrefix(t, "lib") {
			kind = "lib"
		}
		out = append(out, fmt.Sprintf(`{"kind":%q,"source":%q,"name":%q,"from":"1.0","to":"1.1","target":%q,"upgradable":true}`, kind, src, t, t))
	}
	if errs != "" {
		errs = `"` + strings.ReplaceAll(errs, " ", `","`) + `"`
	}
	return `{"items":[` + strings.Join(out, ",") + `],"pins":["mysql@8.4"],"errors":[` + errs + `],"panel":"v1.0.0"}`
}

func apply(target string) (string, string) {
	return "/api/updates/apply", `{"target":"` + target + `","confirm":"` + target + `"}`
}

func TestManyPagesShareOneCheck(t *testing.T) {
	l := newSlowLab(t)
	l.put("check", rows("", "gh"))
	l.close()
	all := func(paths ...string) (got []page) {
		var wg sync.WaitGroup
		var mu sync.Mutex
		for i := range 24 {
			wg.Go(func() {
				p := l.read(paths[i%len(paths)])
				mu.Lock()
				got = append(got, p)
				mu.Unlock()
			})
		}
		if l.calls("update check") == 0 { // nothing to show yet, so they all wait
			l.waitCalls("update check", 1)
			time.Sleep(200 * time.Millisecond)
			l.open()
		}
		wg.Wait()
		return got
	}
	for _, p := range all("/api/updates", "/api/updates?fresh=1") {
		if p.names() != "gh" || p.Checking {
			t.Fatalf("%+v", p)
		}
	}
	if n := l.calls("update check"); n != 1 {
		t.Fatalf("%d checks for the first pages", n)
	}

	l.expire()
	l.put("check", rows("", "gh", "jq"))
	l.close()
	for _, p := range all("/api/updates") { // the gate is closed: whoever waits for the new check never comes back
		if p.names() != "gh" || !p.Checking || p.Failed {
			t.Fatalf("the last list, with the news that a new check is busy: %+v", p)
		}
	}
	l.open()
	l.wait()
	p := l.read("/api/updates")
	if n := l.calls("update check"); p.names() != "gh jq" || p.Checking || n != 2 {
		t.Fatalf("%+v after %d checks", p, n)
	}
}

func TestCheckAgainWaitsForTheNewList(t *testing.T) {
	l := newSlowLab(t)
	l.put("check", rows("", "gh"))
	l.read("/api/updates")
	l.put("check", rows("", "jq"))
	if p := l.read("/api/updates"); p.names() != "gh" || p.Checking {
		t.Fatalf("within 30 minutes: %+v", p)
	}
	if p := l.read("/api/updates?fresh=1"); p.names() != "jq" || p.Checking {
		t.Fatalf("%+v", p)
	}
}

func TestAFailedCheckKeepsTheLastGoodList(t *testing.T) {
	for _, bad := range []struct{ out, code string }{{"", "1"}, {"Homebrew: error", "0"}} {
		l := newSlowLab(t)
		l.put("check", rows("", "gh"))
		first := l.read("/api/updates")
		l.expire()
		l.put("check", bad.out)
		l.put("code", bad.code)
		l.read("/api/updates")
		l.wait()
		for range 3 {
			if p := l.read("/api/updates"); p.names() != "gh" || p.Checked != first.Checked || !p.Failed || p.Checking {
				t.Fatalf("%+v", p)
			}
		}
		if n := l.calls("update check"); n != 2 {
			t.Fatalf("%d checks: the next one after a failure is two minutes later", n)
		}
		if c, _ := l.get("/api/updates?fresh=1"); c != 502 {
			t.Fatalf("Check again has to say that it failed: %d", c)
		}
		if p := l.read("/api/updates"); p.names() != "gh" {
			t.Fatalf("%+v", p)
		}
		l.put("check", rows("", "jq"))
		l.put("code", "0")
		l.advance(3 * time.Minute)
		l.read("/api/updates")
		l.wait()
		if p := l.read("/api/updates"); p.names() != "jq" || p.Failed {
			t.Fatalf("%+v", p)
		}
	}
}

func TestASourceThatCannotBeReadKeepsItsRows(t *testing.T) {
	l := newSlowLab(t)
	l.put("check", rows("", "gh", "npm:9router", "docker:gitea"))
	l.read("/api/updates")
	l.put("check", strings.Replace(rows("homebrew docker:gitea", "npm:uptime-kuma"), `"mysql@8.4"`, "", 1))
	p := l.read("/api/updates?fresh=1")
	if p.names() != "npm:uptime-kuma gh docker:gitea" || !slices.Equal(p.Pins, []string{"mysql@8.4"}) || len(p.Errors) != 2 {
		t.Fatalf("%+v", p)
	}
	l.put("check", rows(""))
	if p := l.read("/api/updates?fresh=1"); p.names() != "" {
		t.Fatalf("%+v", p)
	}
}

// A check has already read the old packages when an update of one of them ends: what was just installed must not be offered again.
func TestAnUpdateThatEndsDuringACheck(t *testing.T) {
	l := newSlowLab(t)
	l.put("check", rows("", "gh", "mise:pnpm"))
	l.close()
	slow := make(chan page)
	go func() { slow <- l.read("/api/updates") }()
	l.waitCalls("update check", 1)
	path, body := apply("mise:pnpm")
	l.job(path, body, "")
	l.put("check", rows("", "gh", "jq"))
	l.open()
	if p := <-slow; p.names() != "gh" || !p.Checking {
		t.Fatalf("%+v", p)
	}
	l.wait()
	if p := l.read("/api/updates"); p.names() != "gh jq" || p.Checking || l.calls("update check") != 2 {
		t.Fatalf("%+v", p)
	}
}

func TestWhatWasInstalledLeavesTheOldList(t *testing.T) {
	l := newSlowLab(t)
	const from, to = "1.0", "1.1"
	for _, c := range []struct{ name, target, script, want string }{
		{"npm app", "npm:9router", "", "gh jq git libpq libuv mise:pnpm"},
		{"formula, and another one that Homebrew took along", "gh", "gh jq", "git libpq libuv npm:9router mise:pnpm"},
		{"a formula that was not updated after all", "git", "", "gh jq git libpq libuv npm:9router mise:pnpm"},
		{"libraries, one of them held back", "lib:all", "libpq", "gh jq git libuv npm:9router mise:pnpm"},
	} {
		formulas := []string{"gh", "jq", "git", "libpq", "libuv"}
		for _, f := range formulas {
			l.use(f, from)
		}
		l.put("check", rows("", append(formulas, "npm:9router", "mise:pnpm")...))
		l.read("/api/updates?fresh=1")
		l.close()
		script := ""
		for _, f := range strings.Fields(c.script) {
			script += "ln -sfn ../Cellar/" + f + "/" + to + " opt/" + f + "\n"
		}
		path, body := apply(c.target)
		l.job(path, body, script)
		if p := l.read("/api/updates"); p.names() != c.want || !p.Checking {
			t.Errorf("%s: %+v", c.name, p)
		}
		l.open()
		l.wait()
	}
}

func TestAPackageWhosePinChangedIsNotOfferedFromTheOldList(t *testing.T) {
	l := newSlowLab(t)
	l.put("check", rows("", "gh", "jq"))
	l.read("/api/updates")
	l.close()
	l.job("/api/updates/pin", `{"name":"gh","pin":true}`, "")
	if p := l.read("/api/updates"); p.names() != "gh? jq" || !p.Checking {
		t.Fatalf("%+v", p)
	}
	l.open()
	l.wait()
	if p := l.read("/api/updates"); p.names() != "gh jq" {
		t.Fatalf("%+v", p)
	}
}

func TestTheUpdateOfThePanelLeavesTheListAlone(t *testing.T) {
	l := newSlowLab(t)
	l.put("check", rows("", "gh"))
	l.read("/api/updates")
	path, body := apply("panel")
	l.job(path, body, "")
	if p := l.read("/api/updates"); p.names() != "gh" || p.Checking {
		t.Fatalf("%+v", p)
	}
}

func TestTheInventoryAnswersAtOnceToo(t *testing.T) {
	l := newSlowLab(t)
	row := func(name string, cask bool) string {
		return fmt.Sprintf(`{"name":%q,"version":"1.0","kind":"tool","cask":%v,"outdated":true,"latest":"1.1"}`, name, cask)
	}
	list := `{"items":[` + strings.Join([]string{row("bat", false), row("bat", true), row("gh", false), row("libx", false), row("liby", false)}, ",") + `],"autoremove":["libx","liby"]}`
	l.put("inventory", list)
	l.read("/api/updates/inventory")
	l.close()
	for _, f := range []string{"bat", "gh", "libx", "liby"} {
		l.use(f, "1.0")
	}
	l.job("/api/packages/remove", `{"name":"bat","cask":false,"confirm":"bat"}`, "rm opt/bat")
	p := l.read("/api/updates/inventory")
	if p.names() != "bat gh libx liby" || !p.Checking {
		t.Fatalf("only the formula, not the app with the same name: %+v", p)
	}
	l.use("gh", "1.1")
	l.job("/api/packages/autoremove", `{"confirm":"`+updates.AutoremoveWord+`","expect":"`+strings.Repeat("a", 12)+`"}`, "rm opt/libx")
	p = l.read("/api/updates/inventory")
	if p.names() != "bat gh liby" || len(p.Autoremove) != 0 || p.Items[1].Version != "1.1" || p.Items[1].Outdated || !p.Items[2].Outdated {
		t.Fatalf("%+v", p)
	}
}

func TestTheWeeklySummaryUsesTheSameCheck(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	t.Cleanup(o.App.BG.Wait)
	o.SetLab("echo x >> " + o.Home + "/n\nprintf '%s' '" + rows("", "gh", "zz-none") + "'\n")
	var wg sync.WaitGroup
	for range 8 {
		wg.Go(func() {
			if n, ok := updates.Waiting(o.App); n != 2 || !ok {
				t.Errorf("%d %v", n, ok)
			}
		})
	}
	wg.Wait()
	o.GetJSON("/api/updates")
	if b, _ := os.ReadFile(o.Home + "/n"); len(b) != 2 {
		t.Fatalf("%d checks", len(b)/2)
	}
}

const saved = ".config/macminiops/panel/updates-check.json"

func TestTheLastListIsThereAfterARestart(t *testing.T) {
	l := newSlowLab(t)
	l.put("check", rows("", "gh", "jq", "npm:9router"))
	first := l.read("/api/updates")
	f := filepath.Join(l.home, saved)
	b, err := os.ReadFile(f)
	fi, _ := os.Stat(f)
	if err != nil || fi.Mode().Perm() != 0o600 {
		t.Fatal(err, fi)
	}
	if left, _ := filepath.Glob(filepath.Join(filepath.Dir(f), ".updates*")); len(left) > 0 {
		t.Fatal(left)
	}
	restart := func(content string) *slowLab {
		n := newSlowLab(t)
		_ = os.MkdirAll(filepath.Dir(filepath.Join(n.home, saved)), 0o700)
		n.put(saved, content)
		n.put("check", rows("", "new"))
		return n
	}

	n := restart(string(b))
	n.close()
	n.use("jq", "1.1") // while the panel was off
	n.use("gh", "1.0")
	if p := n.read("/api/updates"); p.names() != "gh npm:9router?" || p.Checked != first.Checked || !p.Checking {
		t.Fatalf("%+v", p)
	}
	n.open()
	n.wait()
	if p := n.read("/api/updates"); p.names() != "new" {
		t.Fatalf("%+v", p)
	}

	good := string(b)
	at := fmt.Sprintf(`"at":%d`, first.Checked)
	for name, bad := range map[string]string{
		"another version":   strings.Replace(good, `"version":"`+version.Version+`"`, `"version":"v0.0.1"`, 1),
		"half a file":       good[:len(good)/2],
		"from the future":   strings.Replace(good, at, fmt.Sprintf(`"at":%d`, first.Checked+1<<30), 1),
		"without a time":    strings.Replace(good, at, `"at":0`, 1),
		"a wrong type":      strings.Replace(good, at, `"at":"x"`, 1),
		"no list":           `{"version":"` + version.Version + `",` + at + `,"out":null}`,
		"a list of rubbish": `{"version":"` + version.Version + `",` + at + `,"out":{"items":5}}`,
		"too large":         good + strings.Repeat(" ", 1<<20),
		"empty":             "",
	} {
		if bad == good {
			t.Fatalf("%s: wrong test setup", name)
		}
		if p := restart(bad).read("/api/updates"); p.names() != "new" || p.Checking {
			t.Errorf("%s: %+v", name, p)
		}
	}
	// A valid file is filtered like the output of lab.
	n = restart(strings.Replace(good, `"target":"gh"`, `"target":"$(id)"`, 1))
	n.close()
	if p := n.read("/api/updates"); p.names() != "jq npm:9router?" {
		t.Fatalf("%+v", p)
	}
	// What is no ordinary file is not opened: a pipe would hold up the page.
	n = restart("")
	_ = os.Remove(filepath.Join(n.home, saved))
	if err := os.Mkdir(filepath.Join(n.home, saved), 0o700); err != nil {
		t.Fatal(err)
	}
	if p := n.read("/api/updates"); p.names() != "new" {
		t.Fatalf("%+v", p)
	}
}
