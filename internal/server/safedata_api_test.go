package server_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/backup"
	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func writeState(t *testing.T, home, name, body string) {
	t.Helper()
	d := filepath.Join(home, ".config/macminiops")
	if err := os.MkdirAll(d, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(d, name), []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestExtraFoldersRestoreTestAndQueueCallLab(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	for _, c := range []struct{ path, body, call string }{
		{"/api/backups/folders", `{"path":"Documents/kerja baru","action":"add"}`, "[backup][folders][add][Documents/kerja baru]"},
		{"/api/backups/folders", `{"path":"Documents/kerja","action":"remove"}`, "[backup][folders][remove][Documents/kerja]"},
		{"/api/restore/drill/every", `{"days":0}`, "[restore][drill][--every][0]"},
		{"/api/repos/mute", `{"path":"~/Developer/a","on":true}`, "[repos][mute][~/Developer/a]"},
		{"/api/sites/demo/queue", `{"action":"retry","ids":["5"]}`, "[laravel][queue][retry][demo][5]"},
		{"/api/sites/demo/queue", `{"action":"forget"}`, "[laravel][queue][forget][demo]"},
	} {
		if code, b := o.Post(c.path, c.body); code != 200 || !strings.Contains(o.Calls(), c.call) {
			t.Errorf("%s %s: %d %s\n%s", c.path, c.body, code, b, o.Calls())
		}
	}
	before := o.Calls()
	for _, c := range [][2]string{
		{"/api/backups/folders", `{"path":"../x","action":"add"}`}, {"/api/backups/folders", `{"path":"a;b","action":"add"}`}, {"/api/backups/folders", `{"path":"/etc","action":"add"}`}, {"/api/backups/folders", `{"path":"a","action":"run"}`},
		{"/api/restore/drill", `{"name":"../../x"}`}, {"/api/restore/drill/every", `{"days":91}`}, {"/api/restore/drill/every", `{}`},
		{"/api/repos/mute", `{"path":"--all","on":true}`}, {"/api/sites/demo/queue", `{"action":"retry","ids":["--queue=x"]}`}, {"/api/sites/demo/queue", `{"action":"flush"}`},
	} {
		if code, b := o.Post(c[0], c[1]); code != 400 {
			t.Errorf("%s %s should be refused: %d %s", c[0], c[1], code, b)
		}
	}
	for _, p := range []string{"/api/sys/folder?path=-x", "/api/sys/folder", "/api/backups/folders/browse?path=../x"} {
		if code, b := o.GetJSON(p); code != 400 {
			t.Errorf("%s should be refused: %d %s", p, code, b)
		}
	}
	if o.Calls() != before {
		t.Errorf("a refused request reached lab: %s", o.Calls()[len(before):])
	}
}

// What the project prints is not trusted: unknown ids and codes are dropped, and passwords in a message are masked.
func TestQueueAnswerIsCheckedAndMasked(t *testing.T) {
	o := testenv.NewOpsEnv(t, `echo '{"error":"aneh","driver":"database","total":2,"waiting":3,"failed":[{"id":"7","job":"A","why":"mysql://root:sangatrahasia@127.0.0.1/x"},{"id":"--all","job":"B"}],"errors":[{"level":"error","text":"DB_PASSWORD=sangatrahasia","n":1,"at":5}]}'`)
	code, body := o.GetJSON("/api/sites/demo/queue")
	var q deploy.QueueInfo
	if code != 200 || json.Unmarshal([]byte(body), &q) != nil {
		t.Fatalf("%d %s", code, body)
	}
	if q.Error != "boot" || len(q.Failed) != 1 || q.Failed[0].ID != "7" || q.Workers == nil || *q.Waiting != 3 {
		t.Errorf("%s", body)
	}
	if strings.Contains(body, "sangatrahasia") {
		t.Errorf("a password reaches the page: %s", body)
	}
}

// Masking must never cost the answer: a command line that ends in a token used to swallow the closing quote, and the page showed an error instead of the list.
func TestMaskingKeepsTheAnswerReadable(t *testing.T) {
	o := testenv.NewOpsEnv(t, `echo '{"procs":[{"pid":7,"cmd":"alat --token=sangatrahasia"},{"pid":8,"cmd":"lain"}]}'`)
	code, body := o.GetJSON("/api/sys/procs")
	if code != 200 || !strings.Contains(body, `"pid":8`) || strings.Contains(body, "sangatrahasia") {
		t.Errorf("%d %s", code, body)
	}
	long := strings.Repeat("a", 60)
	o = testenv.NewOpsEnv(t, `echo '{"path":"~","rows":[{"name":"`+long+`"},{"name":"key=x"}]}'`)
	if code, body := o.GetJSON("/api/sys/folder?path=~"); code != 200 || !strings.Contains(body, long) || !strings.Contains(body, `"key=x"`) {
		t.Errorf("folder names are needed as they are: %d %s", code, body)
	}
	o = testenv.NewOpsEnv(t, `echo 'lab: folder tidak ada, password=sangatrahasia' >&2; exit 1`)
	if code, body := o.GetJSON("/api/sys/folder?path=~/x"); code != 502 || !strings.Contains(body, "folder tidak ada") || strings.Contains(body, "sangatrahasia") {
		t.Errorf("the reason of lab, masked: %d %s", code, body)
	}
}

func TestLaravelSiteIsRecognised(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if _, b := o.GetJSON("/api/sites/demo/settings"); !strings.Contains(b, `"laravel":false`) {
		t.Errorf("no artisan yet: %s", b)
	}
	if err := os.WriteFile(filepath.Join(o.Home, "Developer/proj/artisan"), []byte("<?php"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, b := o.GetJSON("/api/sites/demo/settings"); !strings.Contains(b, `"laravel":true`) {
		t.Errorf("artisan is there: %s", b)
	}
	if _, b := o.GetJSON("/api/sites/api/settings"); !strings.Contains(b, `"laravel":false`) {
		t.Errorf("a proxy is no Laravel site: %s", b)
	}
}

func TestWorkThatCouldBeLostIsAnAlert(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	find := func(a *core.App, id string) *overview.Alert {
		list, _ := overview.CurrentAlerts(a) // kept for a while, so every question has an environment of its own
		for _, a := range list {
			if a.ID == id {
				return &a
			}
		}
		return nil
	}
	if empty := testenv.NewOpsEnv(t, "").App; find(empty, "backup-drill") != nil || find(empty, "repos") != nil {
		t.Fatal("nothing is known yet, so there is nothing to say")
	}
	now := o.Now().Unix()
	old, young := now-int64(9*24*time.Hour/time.Second), now-3600
	repo := func(p, remote string, n int, at int64) string {
		return fmt.Sprintf(`{"path":%q,"remote":%q,"commits":%d,"oldest":%d}`, p, remote, n, at)
	}
	all := strings.Join([]string{repo("~/Developer/lama", "github.com/a/lama", 3, old), repo("~/Developer/baru", "github.com/a/baru", 2, young), repo("~/Developer/diam", "github.com/a/diam", 5, old), repo("~/Developer/lokal", "", 5, old)}, ",")
	writeState(t, o.Home, "repos.json", `{"at":1,"repos":[`+all+`],"muted":["~/Developer/diam"]}`)
	if names, days := deploy.ReposWaiting(o.App); len(names) != 1 || names[0] != "lama" || days != 9 {
		t.Errorf("%v %d", names, days)
	}
	writeState(t, o.Home, "restore-drill.json", `{"last":{"backup":"20260102-030405","ok":false,"parts":[{"id":"pgsql","ok":false}]}}`)
	if a := find(o.App, "backup-drill"); a == nil || !strings.Contains(a.Detail, "PostgreSQL") || a.Level != "bad" {
		t.Errorf("%+v", a)
	}
	if a := find(o.App, "repos"); a == nil || !strings.Contains(a.Detail, "lama") || a.Level != "warn" {
		t.Errorf("%+v", a)
	}
	for body, want := range map[string]string{
		`{"last":{"backup":"20260102-030405","ok":true,"parts":[]}}`:                                                                            "",
		`{"last":{"backup":"20260102-030405","ok":false,"parts":[{"id":"files","ok":true},{"id":"mysql","ok":false},{"id":"<b>","ok":false}]}}`: "MySQL",
		`{"last":{"backup":"<script>","ok":false,"parts":[{"id":"mysql","ok":false}]}}`:                                                         "",
		`rusak`: "",
	} {
		writeState(t, o.Home, "restore-drill.json", body)
		name, bad := backup.DrillFailed(o.App)
		if (name != "") != (want != "") || strings.Join(bad, ",") != want {
			t.Errorf("%s: %q %v", body, name, bad)
		}
	}
}
