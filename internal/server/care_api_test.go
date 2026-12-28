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

	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/updates"
)

func TestPackageRoutesCallLab(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$2" in list|scan) echo '{"at":5,"auto":true,"projects":[{"path":"~/a"}]}';; esac`)
	o.Stepup()
	for _, c := range []struct{ path, body, call string }{
		{"/api/pkgs/audit/mute", `{"path":"~/MacPanel/wwwroot/a b","on":true}`, "[audit][mute][~/MacPanel/wwwroot/a b]"},
		{"/api/pkgs/audit/mute", `{"path":"~/MacPanel/wwwroot/a","on":false}`, "[audit][unmute][~/MacPanel/wwwroot/a]"},
		{"/api/pkgs/audit/auto", `{"on":false}`, "[audit][auto][off]"},
		{"/api/pkgs/audit/auto", `{"on":true}`, "[audit][auto][on]"},
	} {
		if code, b := o.Post(c.path, c.body); code != 200 || !strings.Contains(o.Calls(), c.call) {
			t.Errorf("%s %s: %d %s\n%s", c.path, c.body, code, b, o.Calls())
		}
	}
	before := o.Calls()
	for _, c := range [][2]string{{"/api/pkgs/audit/mute", `{"path":"--all","on":true}`}, {"/api/pkgs/audit/mute", `{"path":"~/a\nb","on":true}`}, {"/api/pkgs/audit/mute", `{}`}, {"/api/pkgs/audit/auto", `{}`}} {
		if code, b := o.Post(c[0], c[1]); code != 400 {
			t.Errorf("%s %s should be refused: %d %s", c[0], c[1], code, b)
		}
	}
	if o.Calls() != before {
		t.Errorf("a refused request reached lab: %s", o.Calls()[len(before):])
	}
	code, body := o.GetJSON("/api/pkgs/audit")
	if code != 200 || strings.Contains(body, "null") || strings.Contains(o.Calls(), "[audit][scan]") {
		t.Errorf("opening the page must not ask the package servers, and lists are never null: %d %s", code, body)
	}
	if code, _ = o.GetJSON("/api/pkgs/audit?fresh=1"); code != 200 || !strings.Contains(o.Calls(), "[audit][scan][--json]") {
		t.Errorf("fresh=1: %d %s", code, o.Calls())
	}
}

const auditJSON = `{"at":%d,"projects":[
 {"path":"~/www/toko/app","checks":[{"tool":"composer","at":1,"error":"","rows":[{"name":"a","severity":"critical"},{"name":"b","severity":"critical","dev":true},{"name":"c","severity":"high"}]}]},
 {"path":"~/www/quiet","checks":[{"tool":"npm","at":1,"error":"","rows":[{"name":"d","severity":"critical"}]}]},
 {"path":"~/www/fine","checks":[{"tool":"npm","at":1,"error":"","rows":[]}]}],"muted":["~/www/quiet"]}`

// Critical holes that go to the server become an alert; packages for development and projects that were silenced do not.
func TestCriticalPackagesAndEndedVersionsAreAlerts(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if names, n := updates.CriticalPkgs(o.App); n != 0 || names != nil {
		t.Errorf("nothing checked yet: %v %d", names, n)
	}
	writeState(t, o.App.Home, "pkg-audit.json", fmt.Sprintf(auditJSON, o.Now().Unix()))
	if names, n := updates.CriticalPkgs(o.App); n != 1 || !slices.Equal(names, []string{"toko"}) {
		t.Errorf("%v %d", names, n)
	}
	day := func(n int) string { return o.Now().AddDate(0, 0, n).Format("2006-01-02") }
	writeState(t, o.App.Home, "support.json", fmt.Sprintf(`{"rows":[
	 {"kind":"php","name":"PHP","cycle":"8.1","eol":"%s","used":["toko"]},{"kind":"php","name":"PHP","cycle":"8.2","eol":"%s","used":["toko"]},
	 {"kind":"php","name":"PHP","cycle":"8.0","eol":"%s","used":[]},{"kind":"node","name":"Node","cycle":"22","eol":"%s","used":["x"]},
	 {"kind":"laravel","name":"Laravel","cycle":"10","eol":"%s","used":["~/www/toko"]},{"kind":"go","name":"Go","cycle":"1","eol":"","used":["x"]}]}`, day(-3), day(10), day(-30), day(updates.SupportSoon+5), day(-300)))
	ended, soon, days := updates.SupportEnding(o.App)
	if !slices.Equal(ended, []string{"PHP 8.1"}) || !slices.Equal(soon, []string{"PHP 8.2"}) || days < 9 || days > 11 {
		t.Errorf("%v %v %d", ended, soon, days)
	}
	list, _ := overview.CurrentAlerts(o.App)
	codes := map[string]string{}
	for _, a := range list {
		codes[a.Code] = a.Link
	}
	for code, link := range map[string]string{"pkgs.critical": "#/pembaruan/celah", "support.ended": "#/pembaruan/dukungan", "support.soon": "#/pembaruan/dukungan"} {
		if codes[code] != link {
			t.Errorf("alert %s: %q", code, codes[code])
		}
	}
}

func TestTheWeeklyPackageCheck(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	scans := func() int { return strings.Count(o.Calls(), "[audit][scan]") }
	write := func(age time.Duration, more string) {
		writeState(t, o.App.Home, "pkg-audit.json", fmt.Sprintf(`{"at":%d%s}`, o.Now().Add(-age).Unix(), more))
	}
	failed := func(age time.Duration) string {
		return fmt.Sprintf(`,"projects":[{"path":"a","checks":[{"tool":"npm","at":%d,"error":"x"}]}]`, o.Now().Add(-age).Unix())
	}
	passes := `,"again":true`
	day := 24 * time.Hour
	for _, c := range []struct {
		name string
		age  time.Duration
		more string
		want int
	}{
		{"never checked", 0, "none", 1},
		{"checked yesterday", day, "", 0},
		{"a week ago", 7 * day, "", 1},
		{"turned off", 30 * day, `,"auto":false`, 0},
		{"no internet, tried an hour ago", time.Hour, failed(8*day) + passes, 0},
		{"no internet, tried this morning", 7 * time.Hour, failed(8*day) + passes, 1},
		{"a lock file that cannot be read, tried this morning", 7 * time.Hour, failed(8 * day), 0},
		{"the same after a week", 7 * day, failed(14 * day), 1},
		{"failed today, but there is a fresh result", 7 * time.Hour, failed(2*day) + passes, 0},
	} {
		if c.more == "none" {
			os.Remove(filepath.Join(o.App.Home, ".config/macminiops/pkg-audit.json"))
		} else {
			write(c.age, c.more)
		}
		before := scans()
		updates.CareTick(o.App, o.Now())
		if got := scans() - before; got != c.want {
			t.Errorf("%s: %d checks, want %d", c.name, got, c.want)
		}
	}
	if !strings.Contains(o.Calls(), "[support][list]") {
		t.Error("the support dates are not refreshed")
	}
}

// Names only: no value of .env may be in the answer, and a link must not lead to another file.
func TestEnvKeysShowNamesOnly(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	dir := filepath.Join(o.App.Home, "Developer/proj")
	path := "/api/sites/demo/env/keys"
	read := func() sites.EnvKeys {
		t.Helper()
		code, body := o.GetJSON(path)
		var k sites.EnvKeys
		if code != 200 || json.Unmarshal([]byte(body), &k) != nil {
			t.Fatalf("%d %s", code, body)
		}
		for _, secret := range []string{"rahasia", "contoh", "null"} {
			if strings.Contains(body, secret) {
				t.Errorf("%q in the answer: %s", secret, body)
			}
		}
		return k
	}
	if k := read(); k.Sample != "" {
		t.Errorf("no example yet: %+v", k)
	}
	put := func(name, text string) {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(text), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	put(".env.example", "APP_NAME=contoh\nDB_PASSWORD=\nMAIL_HOST=contoh\nNEW_KEY=\n")
	if k := read(); k.Exists || len(k.Missing) != 4 {
		t.Errorf("without .env everything is missing: %+v", k)
	}
	put(".env", "APP_NAME=rahasia\nDB_PASSWORD=rahasia\nMAIL_HOST=\nMINE=rahasia\nMINE=rahasia2\n")
	k := read()
	if k.Sample != ".env.example" || !k.Exists || !slices.Equal(k.Missing, []string{"NEW_KEY"}) || !slices.Equal(k.Empty, []string{"MAIL_HOST"}) || !slices.Equal(k.Extra, []string{"MINE"}) || !slices.Equal(k.Twice, []string{"MINE"}) {
		t.Errorf("%+v", k)
	}
	os.Remove(filepath.Join(dir, ".env.example"))
	os.Symlink(filepath.Join(dir, ".env"), filepath.Join(dir, ".env.example"))
	if k := read(); k.Sample != "" {
		t.Errorf("a link is not followed: %+v", k)
	}
}
