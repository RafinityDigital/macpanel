package updates_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/updates"
	"github.com/RafinityDigital/macpanel/internal/version"
)

type versionsPage struct {
	Version, Status, Latest, URL string
	Since, Checked, First        int64
	News, History                []updates.Entry
}

func runs(t *testing.T, v, commit string, built int64) {
	t.Helper()
	ov, oc, ob := version.Version, version.Commit, version.Built
	version.Version, version.Commit, version.Built = v, commit, built
	t.Cleanup(func() { version.Version, version.Commit, version.Built = ov, oc, ob })
}

func put(t *testing.T, f, text string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(f), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(f, []byte(text), 0o600); err != nil {
		t.Fatal(err)
	}
}

func openVersions(t *testing.T, get func(string) (int, string), lang string) versionsPage {
	t.Helper()
	code, b := get("/api/updates/versions?lang=" + lang)
	var p versionsPage
	if err := json.Unmarshal([]byte(b), &p); err != nil || code != 200 {
		t.Fatalf("%d %v %s", code, err, b)
	}
	return p
}

func entries(list []updates.Entry) string {
	out := []string{}
	for _, e := range list {
		s := e.Version + "/" + e.Lang + "/" + e.State
		for range e.Installs {
			s += "+"
		}
		for _, x := range e.Attempts {
			s += "!" + x.Result
		}
		out = append(out, s)
	}
	return strings.Join(out, " ")
}

const (
	oldEN = "## 1.7.0 (29 December 2026)\n### New\n- <b>x</b> [y](javascript:alert(1))\n## 1.6.0 (28 December 2026)\n### Fixed\n- z\n"
	oldID = "## 1.7.0 (29 Desember 2026)\n### Baru\n- xx\n"
)

func upstreamSays(v string, checked int64) string {
	b, _ := json.Marshal(map[string]any{"ok": true, "version": v, "checked": checked, "url": "https://github.com/o/r/releases/tag/" + v,
		"notes": map[string]string{"en": "## 1.9.0 (31 December 2026)\n### New\n- n\n## 1.8.0 (30 December 2026)\n### New\n- m\n" + oldEN, "id": "## 1.8.0 (30 Desember 2026)\n### Baru\n- mm\n" + oldID}})
	return "printf '%s' '" + string(b) + "'\n"
}

func TestVersionsPage(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	now := o.App.Now().Unix()
	runs(t, "v1.7.0", "abc1234", now-60)
	repo := filepath.Join(o.App.Root, "server/panel")
	put(t, filepath.Join(repo, "CHANGELOG.md"), oldEN)
	put(t, filepath.Join(repo, "CHANGELOG.id.md"), oldID)

	p := openVersions(t, o.GetJSON, "id")
	if p.Status != "nogit" || p.Version != "v1.7.0" || p.Since != now || p.First != now || len(p.News) != 0 || entries(p.History) != "1.7.0/id/now+ 1.6.0/en/" {
		t.Errorf("without git: %+v %s", p, entries(p.History))
	}
	if strings.Contains(o.Calls(), "[update]") {
		t.Errorf("lab was asked: %s", o.Calls())
	}
	if p = openVersions(t, o.GetJSON, "en"); entries(p.History) != "1.7.0/en/now+ 1.6.0/en/" || p.History[0].Sections[0].Items[0] != "<b>x</b> [y](javascript:alert(1))" {
		t.Errorf("%+v", p.History)
	}

	put(t, filepath.Join(repo, ".git/FETCH_HEAD"), "x")
	o.SetLab("echo \"[$*]\" >> \"$HOME/asked\"\nexit 1\n")
	for range 2 {
		if p = openVersions(t, o.GetJSON, "id"); p.Status != "unknown" || entries(p.History) == "" {
			t.Errorf("lab fails: %+v", p)
		}
	}
	o.Advance(2 * time.Minute)
	o.SetLab("echo \"[$*]\" >> \"$HOME/asked\"\n" + upstreamSays("v1.7.0", 0))
	if p = openVersions(t, o.GetJSON, "id"); p.Status != "unknown" {
		t.Errorf("never compared: %+v", p)
	}
	put(t, filepath.Join(repo, ".git/FETCH_HEAD"), "xy")
	_ = os.Chtimes(filepath.Join(repo, ".git/FETCH_HEAD"), time.Unix(1, 0), time.Unix(1, 0))
	o.SetLab("echo \"[$*]\" >> \"$HOME/asked\"\n" + upstreamSays("v1.7.0", now-5))
	if p = openVersions(t, o.GetJSON, "id"); p.Status != "latest" || p.Checked != now-5 || len(p.News) != 0 {
		t.Errorf("the latest: %+v", p)
	}
	_ = os.Chtimes(filepath.Join(repo, ".git/FETCH_HEAD"), time.Unix(2, 0), time.Unix(2, 0))
	o.SetLab("echo \"[$*]\" >> \"$HOME/asked\"\n" + upstreamSays("v1.9.0", now-3))
	for range 3 {
		p = openVersions(t, o.GetJSON, "id")
	}
	if p.Status != "new" || p.Latest != "v1.9.0" || p.URL != "https://github.com/o/r/releases/tag/v1.9.0" || entries(p.News) != "1.9.0/en/skipped 1.8.0/id/skipped" || entries(p.History) != "1.7.0/id/now+ 1.6.0/en/" {
		t.Errorf("two versions behind: %+v\n%s\n%s", p, entries(p.News), entries(p.History))
	}
	if b, _ := os.ReadFile(filepath.Join(o.Home, "asked")); strings.Count(string(b), "[update panel --notes]\n") != 4 || strings.Count(string(b), "\n") != 4 {
		t.Errorf("lab may only read the notes, once per fetch: %s", b)
	}
	for _, bad := range []string{"", "?lang=fr", "?lang=../id"} {
		if c, _ := o.GetJSON("/api/updates/versions" + bad); c != 400 {
			t.Errorf("%q: %d", bad, c)
		}
	}

	// Both files damaged or gone: what happened on this Mac is still there.
	put(t, filepath.Join(repo, "CHANGELOG.md"), "\x00\xff<<<<")
	_ = os.Remove(filepath.Join(repo, "CHANGELOG.id.md"))
	if p = openVersions(t, o.GetJSON, "id"); entries(p.History) != "1.7.0//now+" {
		t.Errorf("%s", entries(p.History))
	}
}

func TestVersionsAreRecordedOnce(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	now := o.App.Now()
	at := now.Add(-26 * time.Hour).Local()
	put(t, filepath.Join(o.Home, "Library/Logs/panel.log"), strings.Repeat("MacPanel v1.6.0 (commit aaaa111, dibangun "+at.Format("2006-01-02 15:04")+")\n", 3))
	starts := func(v string) { // a panel that has just started, with the same database
		runs(t, v, "bbbb222", 0)
		fresh := server.NewApp(o.App.Store, nil, core.Config{})
		fresh.Home, fresh.Root, fresh.Now = o.App.Home, o.App.Root, o.App.Now
		var wg sync.WaitGroup
		for range 8 {
			wg.Go(func() { updates.NoteVersions(fresh) })
		}
		wg.Wait()
	}
	list := func() string {
		rows, err := o.App.Store.PanelVersions()
		if err != nil {
			t.Fatal(err)
		}
		s := ""
		for _, r := range rows {
			s += r.Version + " " + r.Result + ", "
		}
		return s
	}
	state := func(state, from, to string, started int64, pid int) {
		put(t, filepath.Join(o.Home, ".config/macminiops/self-update/state.json"), fmt.Sprintf(`{"state":%q,"step":"check","from":%q,"to":%q,"error":"start","started":%d,"ended":0,"pid":%d}`, state, from, to, started, pid))
		if err := os.Chtimes(filepath.Join(o.Home, ".config/macminiops/self-update/state.json"), now, now); err != nil {
			t.Fatal(err)
		}
	}
	want := func(step, rows string) {
		t.Helper()
		if got := list(); got != rows {
			t.Errorf("%s: %s", step, got)
		}
	}
	state("running", "v1.6.0", "v1.7.0", 100, os.Getpid())
	starts("v1.7.0")
	want("the updater is still checking it", "")
	state("ok", "v1.6.0", "v1.7.0", 100, 0)
	starts("v1.7.0")
	starts("v1.7.0")
	want("the log comes first", "v1.6.0 ok, v1.7.0 ok, ")
	state("failed", "v1.7.0", "v1.8.0", 200, 0)
	starts("v1.7.0")
	starts("v1.7.0")
	want("one attempt", "v1.6.0 ok, v1.7.0 ok, v1.8.0 failed, ")
	state("running", "v1.7.0", "v1.8.0", 300, 1<<30)
	starts("v1.7.0")
	want("cut off", "v1.6.0 ok, v1.7.0 ok, v1.8.0 failed, v1.8.0 cut, ")
	state("undone", "v1.7.0", "v1.8.0", 300, 0)
	starts("v1.7.0")
	state("running", "v1.7.0", "v1.8.0", 300, 1<<30)
	starts("v1.7.0")
	want("the Mac was only asleep, and the update went on", "v1.6.0 ok, v1.7.0 ok, v1.8.0 failed, v1.8.0 undone, ")
	state("running", "v1.7.0", "v1.8.0", 400, 1<<30)
	starts("v1.7.0")
	starts("v1.8.0")
	want("cut off after the new version had started", "v1.6.0 ok, v1.7.0 ok, v1.8.0 failed, v1.8.0 undone, v1.8.0 ok, ")
	starts("v1.7.0")
	starts("v1.8.0-dirty")
	if !strings.HasSuffix(list(), "v1.8.0 ok, v1.7.0 ok, v1.8.0 cut, v1.8.0-dirty ok, ") {
		t.Errorf("older and changed versions: %s", list())
	}
}

func TestAFailedAttemptIsKeptBeforeTheNextOne(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	runs(t, "v1.7.0", "abc1234", 0)
	put(t, filepath.Join(o.Home, ".config/macminiops/self-update/state.json"), `{"state":"failed","step":"build","from":"v1.7.0","to":"v1.8.0","error":"build","started":100,"ended":200}`)
	if c, b := o.Post("/api/updates/apply", `{"target":"panel","confirm":"panel"}`); c != 202 {
		t.Fatal(c, b)
	}
	rows, _ := o.App.Store.PanelVersions()
	if len(rows) != 2 || rows[1].Result != "failed" || rows[1].At != 200 || rows[1].Error != "build" || rows[1].From != "v1.7.0" {
		t.Errorf("%+v", rows)
	}
}

func TestVersionsHasTheAccessOfTheUpdatesPage(t *testing.T) {
	for _, k := range []struct{ a, b string }{{"/api/updates", "/api/updates/versions"}} {
		s1, _ := core.TokenScope("GET", k.a)
		s2, _ := core.TokenScope("GET", k.b)
		if s1 != s2 || core.OperatorScope("GET", k.a) != core.OperatorScope("GET", k.b) {
			t.Errorf("tokens %q %q", s1, s2)
		}
	}
	o := testenv.NewOpsEnv(t, "")
	st := o.App.Store
	st.CreateAccount("budi", "x", []byte("x"), store.RoleViewer, 1)
	if _, err := st.DB.Exec("UPDATE users SET must_change=0"); err != nil {
		t.Fatal(err)
	}
	for role, want := range map[string]int{store.RoleViewer: 200, store.RoleOperator: 403} {
		if _, err := st.DB.Exec("UPDATE users SET role=?, role_id=1 WHERE name='budi'", role); err != nil {
			t.Fatal(err)
		}
		tok, ss := st.NewSession(st.GetUser("budi").ID, "full", o.Now())
		if c, b := o.As(tok, ss.CSRF, "GET", "/api/updates/versions?lang=id", ""); c != want {
			t.Errorf("%s: %d %.200s", role, c, b)
		}
	}
	if w := o.Do("GET", "/api/updates/versions?lang=id", "", "", "", nil); w.Code != 401 {
		t.Errorf("without a session: %d", w.Code)
	}
}
