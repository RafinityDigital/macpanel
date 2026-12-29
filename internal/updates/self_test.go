package updates_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/updates"
)

func writeSelf(t *testing.T, home, body string, age time.Duration) {
	t.Helper()
	f := filepath.Join(home, ".config/macminiops/self-update/state.json")
	if err := os.MkdirAll(filepath.Dir(f), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(f, []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
	at := time.Now().Add(-age)
	if err := os.Chtimes(f, at, at); err != nil {
		t.Fatal(err)
	}
}

func TestReadSelf(t *testing.T) {
	home, me := t.TempDir(), os.Getpid()
	if r := updates.ReadSelf(home, time.Now()); r.State != "" {
		t.Fatalf("never updated: %+v", r)
	}
	run := func(state, step, errCode string, pid int) string {
		return fmt.Sprintf(`{"state":%q,"step":%q,"from":"v1.0.0","to":"v2.0.0","error":%q,"started":1,"ended":2,"pid":%d}`, state, step, errCode, pid)
	}
	for _, c := range []struct {
		name, body  string
		age         time.Duration
		state, step string
		err         string
	}{
		{"running", run("running", "save", "", me), 0, "running", "save", ""},
		{"its process is gone", run("running", "save", "", 1<<30), 0, "cut", "save", ""},
		{"its number belongs to another program now", run("running", "save", "", me), time.Hour, "cut", "save", ""},
		{"no process number", run("running", "save", "", 0), 0, "cut", "save", ""},
		{"done long ago", run("undone", "check", "start", me), time.Hour, "undone", "check", "start"},
		{"no finished build, and none made here", run("failed", "build", "download", me), 0, "failed", "build", "download"},
		{"a package that was refused", run("failed", "build", "package", me), 0, "failed", "build", "package"},
		{"codes the UI has no text for", run("failed", "<b>", "<b>", me), 0, "failed", "build", "unknown"},
		{"an unknown state", run("<b>", "build", "", me), 0, "", "", ""},
		{"a version that is none", strings.Replace(run("ok", "check", "", me), "v2.0.0", "<b>", 1), 0, "", "", ""},
		{"half a file", `{"state":"ok"`, 0, "", "", ""},
	} {
		writeSelf(t, home, c.body, c.age)
		if r := updates.ReadSelf(home, time.Now()); r.State != c.state || r.Step != c.step || r.Error != c.err {
			t.Errorf("%s: %+v", c.name, r)
		}
	}
}

func TestSelfPageShowsTheEndOfTheLogWithoutSecrets(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	writeSelf(t, o.App.Home, fmt.Sprintf(`{"state":"running","step":"build","from":"v1.0.0","to":"v2.0.0","pid":%d}`, os.Getpid()), time.Since(o.App.Now()))
	log := filepath.Join(o.App.Home, "Library/Logs/macminiops-self-update.log")
	if err := os.MkdirAll(filepath.Dir(log), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(log, []byte("first line\n"+strings.Repeat("a line of the build\n", 4000)+"password=hunter2\nlast line\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	code, body := o.GetJSON("/api/updates/self")
	var r struct {
		Run          updates.SelfRun
		Version, Log string
	}
	if err := json.Unmarshal([]byte(body), &r); err != nil || code != 200 {
		t.Fatal(code, err, body)
	}
	if r.Run.State != "running" || r.Run.To != "v2.0.0" || r.Version == "" {
		t.Errorf("%+v", r.Run)
	}
	if !strings.HasSuffix(r.Log, "last line\n") || strings.Contains(r.Log, "first line") || strings.Contains(r.Log, "hunter2") {
		t.Errorf("log: %.200q", r.Log)
	}
}

func TestNewsOfANewVersion(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	say := func(s string) { o.SetLab("printf '%s' '" + s + "'\n") }
	for _, c := range []struct {
		lab  string
		read bool
		want string
	}{
		{`{"ok":true,"version":"v1.0.0","latest":"v2.0.0","behind":3}`, true, "v2.0.0"},
		{`{"ok":false}`, false, "v2.0.0"}, // no internet says nothing about the version
		{`not json`, false, "v2.0.0"},
		{`{"ok":true,"version":"v2.0.0","latest":"v2.0.0","behind":0}`, true, ""},
		{`{"ok":true,"latest":"<b>","behind":3}`, true, ""},
	} {
		say(c.lab)
		if got := updates.LookForNews(o.App); got != c.read || updates.NewPanelVersion(o.App) != c.want {
			t.Errorf("%s: read %v, version %q", c.lab, got, updates.NewPanelVersion(o.App))
		}
	}
	// The Updates page has just looked as well: the bell follows it.
	item := `{"kind":"panel","source":"git","name":"macpanel","from":"v2.0.0","to":"v3.0.0","target":"panel","upgradable":true}`
	for _, c := range []struct{ lab, want string }{
		{`{"panel":"v2.0.0","items":[` + item + `]}`, "v3.0.0"},
		{`{"panel":"","items":[],"errors":["panel"]}`, "v3.0.0"},
		{`{"panel":"v3.0.0","items":[]}`, ""},
	} {
		say(c.lab)
		o.GetJSON("/api/updates?fresh=1")
		if got := updates.NewPanelVersion(o.App); got != c.want {
			t.Errorf("%s: %q", c.lab, got)
		}
	}
}

func TestThePanelIsNotReplacedWhileAJobRuns(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	const body = `{"target":"panel","confirm":"panel"}`
	id := o.App.Store.AddJob("admin", "backup_run ", "berjalan", "", 0, time.Now())
	if c, b := o.Post("/api/updates/apply", body); c != 409 || !strings.Contains(b, "err.updates.other_job_running") {
		t.Fatalf("%d %s", c, b)
	}
	if strings.Contains(o.Calls(), "update apply panel") {
		t.Fatal("lab was called")
	}
	o.App.Store.FinishJob(id, "ok", 0, "", time.Now())
	if c, b := o.Post("/api/updates/apply", body); c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	for _, extra := range []string{`"allow_major":true`, `"no_backup":true`} {
		if c, _ := o.Post("/api/updates/apply", strings.Replace(body, "}", ","+extra+"}", 1)); c != 400 {
			t.Errorf("%s: %d", extra, c)
		}
	}
}
