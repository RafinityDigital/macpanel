package server_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const (
	sharedSock = "unix:/opt/homebrew/var/run/php-fpm-dev-8.4.sock;"
	demoSock   = "unix:/opt/homebrew/var/run/macpanel-site/demo/php-fpm-dev-8.4.sock;"
	otherSock  = "unix:/opt/homebrew/var/run/macpanel-site/api/php-fpm-dev-8.4.sock;"
	damagedBox = `{"version":1,"sites":{"demo":{"on":tru`
)

// ---------- the nginx config ----------

func TestSavingKeepsAnIsolatedSiteInItsBox(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	model := o.GoodModel("php")
	if c, b := o.Settings("demo", testenv.WithExtra(model, `"replace":true`)); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if conf := o.SiteConf("demo"); !strings.Contains(conf, demoSock) || strings.Contains(conf, sharedSock) {
		t.Fatalf("the site was taken out of its box:\n%s", conf)
	}
	if _, b := o.GetJSON("/api/sites/demo/settings"); !strings.Contains(b, `"kind":"template"`) {
		t.Errorf("its own config reads as edited by hand: %s", b)
	}
	// What the CLI does when it isolates a site that the panel made: only the socket changes, in either direction.
	if c, b := o.Settings("demo", strings.Replace(model, `"max_body_mb":64`, `"max_body_mb":65`, 1)); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	conf := o.SiteConf("demo")
	o.SetFile("sites/demo.conf", strings.ReplaceAll(conf, demoSock, sharedSock))
	if _, b := o.GetJSON("/api/sites/demo/settings"); !strings.Contains(b, `"kind":"template"`) {
		t.Errorf("a config with the shared PHP: %s", b)
	}
	o.SetFile("sites/demo.conf", strings.ReplaceAll(conf, demoSock, otherSock))
	if _, b := o.GetJSON("/api/sites/demo/settings"); strings.Contains(b, `"kind":"template"`) {
		t.Errorf("the PHP of another site is not the output of the panel: %s", b)
	}
	if n := strings.Count(o.Calls(), "[isolate][_php]"); n != 1 {
		t.Errorf("its PHP was started %d times, and only the first save changed the socket", n)
	}
}

// Isolating the site was cut short: the record says so already, and its PHP is not there yet.
func TestNginxIsNotSentToAPHPThatIsNotThere(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	o.SetFile("php-fail", "x")
	before := o.SiteConf("demo")
	if c, b := o.Settings("demo", testenv.WithExtra(o.GoodModel("php"), `"replace":true`)); c != 422 || !strings.Contains(b, "config lama dipulihkan") {
		t.Errorf("%d %s", c, b)
	}
	if o.SiteConf("demo") != before || strings.Contains(o.Calls(), "[nginx][reload]") {
		t.Errorf("the site was sent to it:\n%s", o.Calls())
	}
}

func TestSitesThatAreNotIsolatedKeepTheSharedPHP(t *testing.T) {
	for _, record := range []string{"", strings.Replace(testenv.IsolateRecord, `"on":true`, `"on":false`, 1)} {
		o := testenv.NewIsolateEnv(t)
		o.SetFile("server/isolate/isolate.json", record)
		if c, b := o.Settings("demo", testenv.WithExtra(o.GoodModel("php"), `"replace":true`)); c != 200 || !strings.Contains(o.SiteConf("demo"), sharedSock) {
			t.Errorf("%q: %d %s", record, c, b)
		}
	}
}

func TestADamagedIsolationRecordStopsEverySave(t *testing.T) {
	bad := map[string]string{"cut off": damagedBox, "another version": strings.Replace(testenv.IsolateRecord, `"version":1`, `"version":2`, 1), "no state": strings.Replace(testenv.IsolateRecord, `"on":true,`, ``, 1),
		"no sites": `{"version":1}`, "a wrong name": strings.Replace(testenv.IsolateRecord, `"api"`, `"../api"`, 1), "a wrong permission": strings.Replace(testenv.IsolateRecord, `"kind":"read"`, `"kind":"all"`, 1), "empty": " "}
	for name, record := range bad {
		o := testenv.NewIsolateEnv(t)
		o.SetFile("server/isolate/isolate.json", record)
		o.Stepup()
		before, calls := o.SiteConf("demo"), o.Calls()
		for _, mode := range []string{"php", "statis"} {
			if c, b := o.Settings("demo", testenv.WithExtra(o.GoodModel(mode), `"replace":true`)); c != 409 || !strings.Contains(b, "err.sites.isolate_record") {
				t.Errorf("%s, settings of a %s site: %d %s", name, mode, c, b)
			}
		}
		for _, sock := range []string{demoSock, sharedSock} {
			if c, b := o.RawEdit("demo", phpConf(o.App, o.Public(), sock)); c != 400 || !strings.Contains(b, "err.sites.isolate_record") && !strings.Contains(b, "catatan isolasi") {
				t.Errorf("%s, config editor: %d %s", name, c, b)
			}
		}
		if c, _ := o.Post("/api/sites/demo/isolate/on", `{}`); c != 409 {
			t.Errorf("%s, isolate: %d", name, c)
		}
		if o.SiteConf("demo") != before || o.Calls() != calls {
			t.Errorf("%s: something was changed: %s", name, o.Calls()[len(calls):])
		}
	}
}

// held is a config as `macpanel isolate` leaves it: the first line of every server block keeps nginx from following links in the folder of the site.
func held(a *core.App, name, conf string) string {
	return strings.ReplaceAll(conf, "server {\n", "server {\n    include "+a.NginxDir+"/links/"+name+".conf;\n")
}

// phpConf is a config that passes every other rule.
func phpConf(a *core.App, root, sock string) string {
	return "server {\n    listen 443 ssl;\n    server_name demo.lab;\n    include " + a.NginxDir + "/snippets/tailnet_only.conf;\n    ssl_certificate " + a.CertDir + "/demo.lab.pem;\n    ssl_certificate_key " + a.CertDir + "/demo.lab-key.pem;\n    root " + root +
		";\n    location ~ \\.php$ {\n        fastcgi_pass " + sock + "\n        include /opt/homebrew/etc/nginx/fastcgi_params;\n        fastcgi_param SCRIPT_FILENAME $realpath_root$fastcgi_script_name;\n    }\n}\n"
}

func TestOnlyTheSocketOfTheSiteItselfIsAccepted(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	check := func(sock string) error {
		return sites.CheckConf(o.App, "demo", held(o.App, "demo", phpConf(o.App, o.Public(), sock)))
	}
	if err := check(demoSock); err != nil {
		t.Errorf("its own: %v", err)
	}
	for _, sock := range []string{otherSock, sharedSock, strings.Replace(demoSock, "/demo/", "/demo/../api/", 1), strings.Replace(demoSock, "/demo/", "/", 1), strings.Replace(demoSock, "macpanel-site", "macpanel-preview", 1)} {
		if check(sock) == nil {
			t.Errorf("accepted for an isolated site: %s", sock)
		}
	}
	o.SetFile("server/isolate/isolate.json", "")
	if err := check(sharedSock); err != nil {
		t.Errorf("the shared PHP of a site that is not isolated: %v", err)
	}
	if check(otherSock) == nil {
		t.Error("the box of another site is open to every site")
	}
}

func TestAnIsolatedSiteKeepsItsKindAndFolder(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	o.SetFile("Developer/lain/public/index.php", "<?php")
	o.SetFile("Developer/proj/web/index.php", "<?php")
	o.SetFile("Developer/proj/composer.json", "{}")
	o.Stepup()
	before := o.SiteConf("demo")
	other := strings.Replace(o.GoodModel("php"), "/proj/public", "/lain/public", 1)
	for _, m := range []string{other, o.GoodModel("statis"), o.GoodModel("proxy")} {
		if c, b := o.Settings("demo", testenv.WithExtra(m, `"replace":true`)); c != 409 || !strings.Contains(b, "err.sites.isolate_fixed") {
			t.Errorf("%s: %d %s", m, c, b)
		}
	}
	if o.SiteConf("demo") != before {
		t.Error("the config was changed")
	}
	// Another served folder of the same project is no problem for its box.
	if c, b := o.Settings("demo", testenv.WithExtra(strings.Replace(o.GoodModel("php"), "/proj/public", "/proj/web", 1), `"replace":true`)); c != 200 {
		t.Errorf("%d %s", c, b)
	}
}

func TestAnotherPHPVersionStartsThePHPInTheBoxAgain(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	o.SetFile("sites/demo.conf", strings.Replace(o.SiteConf("demo"), sharedSock, demoSock, 1))
	before := o.SiteConf("demo")
	newer := testenv.WithExtra(strings.Replace(o.GoodModel("php"), "8.4", "8.5", 1), `"replace":true`)

	o.SetFile("php-fail", "x")
	if c, b := o.Settings("demo", newer); c != 422 || !strings.Contains(b, "config lama dipulihkan") || o.SiteConf("demo") != before {
		t.Errorf("its PHP does not start: %d %s", c, b)
	}
	if n := strings.Count(o.Calls(), "[isolate][_php][demo]"); n != 2 || strings.Contains(o.Calls(), "[nginx][reload]") {
		t.Errorf("the old version has to run again, and nginx never saw the new config: %d\n%s", n, o.Calls())
	}
	o.SetFile("php-fail", "")
	calls := len(o.Calls())
	if c, b := o.Settings("demo", newer); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	got := o.Calls()[calls:]
	if php, reload := strings.Index(got, "[isolate][_php][demo]"), strings.Index(got, "[nginx][reload]"); php < 0 || reload < php {
		t.Errorf("nginx may only be sent to a PHP that answers:\n%s", got)
	}
	if !strings.Contains(o.SiteConf("demo"), "macpanel-site/demo/php-fpm-dev-8.5.sock") {
		t.Error(o.SiteConf("demo"))
	}
}

func TestRestoringAnOldConfigUsesThePHPOfNow(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	o.Stepup()
	o.App.Store.AddVersion("demo", "admin", phpConf(o.App, o.Public(), sharedSock), "lama", o.Now())
	id := o.App.Store.Versions("demo")[0].ID
	restore := func() string {
		if c, b := o.Post("/api/sites/demo/restore", fmt.Sprintf(`{"id":%d}`, id)); c != 200 {
			t.Fatalf("%d %s", c, b)
		}
		return o.SiteConf("demo")
	}
	if conf := restore(); conf != held(o.App, "demo", phpConf(o.App, o.Public(), demoSock)) {
		t.Errorf("a version from before took the site out of its box:\n%s", conf)
	}
	o.SetFile("server/isolate/isolate.json", "")
	o.App.Store.AddVersion("demo", "admin", held(o.App, "demo", phpConf(o.App, o.Public(), demoSock)), "terisolasi", o.Now())
	id = o.App.Store.Versions("demo")[0].ID
	if conf := restore(); conf != phpConf(o.App, o.Public(), sharedSock) {
		t.Errorf("a version from its time in the box left the site without PHP, or with a file that is gone:\n%s", conf)
	}
}

// ---------- links in the folder of an isolated site ----------

func TestNginxIsHeldInTheFolderOfAnIsolatedSite(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	line := "server {\n    include " + o.App.NginxDir + "/links/demo.conf;\n"
	for _, https := range []string{"true", "false"} {
		if c, b := o.Settings("demo", testenv.WithExtra(strings.Replace(o.GoodModel("php"), `"force_https":true`, `"force_https":`+https, 1), `"replace":true`)); c != 200 {
			t.Fatalf("%d %s", c, b)
		}
		if conf := o.SiteConf("demo"); strings.Count(conf, "server {\n") != 2 || strings.Count(conf, line) != 2 {
			t.Errorf("force_https %s: both blocks need the line:\n%s", https, conf)
		}
	}
	o.SetFile("server/isolate/isolate.json", "")
	if c, b := o.Settings("demo", testenv.WithExtra(o.GoodModel("php"), `"replace":true`)); c != 200 || strings.Contains(o.SiteConf("demo"), "/links/") {
		t.Errorf("a site that is not isolated: %d %s\n%s", c, b, o.SiteConf("demo"))
	}
}

// What the CLI adds is no edit by hand: not in a config of the panel, and not in one of addsite.sh. An app has no PHP that would tell the two apart.
func TestTheLineOfTheIsolationIsNoEditByHand(t *testing.T) {
	for _, kind := range []string{"php", "wordpress", "proxy"} {
		o := testenv.NewSiteEnv(t)
		putSite(t, o, o.Home, kind)
		a := testenv.AppOf(o)
		own := strings.NewReplacer("/var/run/php-fpm-dev-", "/var/run/macpanel-site/toko/php-fpm-dev-")
		box := func(conf, name string) string { return held(a, name, own.Replace(conf)) }
		put := func(conf string) settingsOut {
			if err := os.WriteFile(a.SiteFile("toko"), []byte(conf), 0o644); err != nil {
				t.Fatal(err)
			}
			return siteSettings(t, o, "toko")
		}
		was, before := siteSettings(t, o, "toko"), o.SiteConf("toko")
		if s := put(box(before, "toko")); s.Kind != "legacy" || fmt.Sprintf("%+v", *s.Model) != fmt.Sprintf("%+v", *was.Model) {
			t.Errorf("%s from addsite.sh: %s %+v", kind, s.Kind, s.Model)
		}
		if s := put(box(before, "lain")); s.Kind != "custom" {
			t.Errorf("%s with the line of another site: %s", kind, s.Kind)
		}
		put(before)
		if c, b := saveModel(o, "toko", was.Model, false); c != 200 {
			t.Fatalf("%s: %d %s", kind, c, b)
		}
		saved := o.SiteConf("toko")
		if s := put(box(saved, "toko")); s.Kind != "template" {
			t.Errorf("%s from the panel: %s", kind, s.Kind)
		}
		if s := put(box(saved, "toko") + "# manual\n"); s.Kind != "custom" {
			t.Errorf("%s that really was edited: %s", kind, s.Kind)
		}
	}
}

func TestAnIsolatedSiteCannotLoseTheLineThatHoldsNginx(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	good := held(o.App, "demo", phpConf(o.App, o.Public(), demoSock)+phpConf(o.App, o.Public(), demoSock))
	line := "    include " + o.App.NginxDir + "/links/demo.conf;\n"
	check := func(conf string) string {
		if err := sites.CheckConf(o.App, "demo", conf); err != nil {
			return err.Error()
		}
		return ""
	}
	if why := check(good); why != "" {
		t.Fatal(why)
	}
	for what, conf := range map[string]string{
		"in one block only": strings.Replace(good, line, "", 1), "in a comment": strings.Replace(good, line, "    #"+line, 1),
		"in a location": strings.Replace(strings.Replace(good, line, "", 1), "    location ~ \\.php$ {\n", "    location ~ \\.php$ {\n"+line, 1),
	} {
		if why := check(conf); !strings.Contains(why, "situs terisolasi wajib 'include "+o.App.NginxDir+"/links/demo.conf;'") {
			t.Errorf("%s: %q", what, why)
		}
	}
	for what, conf := range map[string]string{
		"of another site": strings.Replace(good, line, line+strings.Replace(line, "demo", "api", 1), 1), "by a detour": strings.Replace(good, line, line+strings.Replace(line, "links/demo", "links/../links/api", 1), 1),
		"switched off by hand": strings.Replace(good, line, line+"    disable_symlinks off;\n", 1), "switched off in a location": strings.Replace(good, "        fastcgi_pass", "        disable_symlinks off;\n        fastcgi_pass", 1),
	} {
		if check(conf) == "" {
			t.Errorf("accepted: the line %s", what)
		}
	}
	o.SetFile("server/isolate/isolate.json", "")
	if why := check(phpConf(o.App, o.Public(), sharedSock)); why != "" {
		t.Errorf("a site that is not isolated needs no line: %s", why)
	}
	if check(strings.Replace(line, "demo", "api", 1)+phpConf(o.App, o.Public(), sharedSock)) == "" {
		t.Error("the file of another site is open to every site")
	}
}

func TestThePHPLogOfAnIsolatedSiteIsItsOwn(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	line := "[01-Jan-2027 10:00:00 UTC] PHP Warning:  milik-sendiri in /elsewhere/x.php on line 3"
	o.SetFile("server/isolate/demo/log/php.log", line+"\n")
	o.SetFile("php-fpm-dev-8.4.log", "[01-Jan-2027 10:00:00 UTC] PHP Warning:  milik-bersama\n")
	o.App.ErrLog = filepath.Join(o.Home, "nginx/logs/error.log") // the shared PHP log is two folders above it
	o.SetFile("nginx/php-fpm-dev-8.4.log", "[01-Jan-2027 10:00:00 UTC] PHP Warning:  milik-bersama\n")
	read := func() string { _, b := o.GetJSON("/api/sites/demo/logs?kind=php"); return b }
	if b := read(); strings.Contains(b, "milik-sendiri") || !strings.Contains(b, "milik-bersama") {
		t.Errorf("with the shared PHP: %s", b)
	}
	o.SetFile("sites/demo.conf", strings.Replace(o.SiteConf("demo"), sharedSock, demoSock, 1))
	if b := read(); !strings.Contains(b, "milik-sendiri") || strings.Contains(b, "milik-bersama") {
		t.Errorf("in its box: %s", b)
	}
}

// ---------- the routes ----------

type isolateAnswer struct {
	State  string
	Why    string
	Error  string
	Allow  []struct{ Kind, What string }
	Hidden bool
	Denied *struct {
		Readable bool
		Rows     []struct {
			Program, What string
			Never         bool
			Offer         []string
		}
	}
}

func readIsolate(t *testing.T, body string) isolateAnswer {
	t.Helper()
	var d isolateAnswer
	if err := json.Unmarshal([]byte(body), &d); err != nil {
		t.Fatalf("%v: %s", err, body)
	}
	return d
}

func TestTheStateOfOneSite(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	get := func() isolateAnswer {
		t.Helper()
		c, b := o.GetJSON("/api/sites/demo/isolate")
		if c != 200 {
			t.Fatalf("%d %s", c, b)
		}
		return readIsolate(t, b)
	}
	d := get()
	if d.State != "on" || len(d.Allow) != 1 || d.Allow[0].What != "/srv/data" || d.Denied == nil || len(d.Denied.Rows) != 2 {
		t.Fatalf("%+v", d)
	}
	if r := d.Denied.Rows; fmt.Sprint(r[0].Offer) != "[read /srv/other]" || r[1].Offer != nil || !r[1].Never {
		t.Errorf("%+v", r)
	}
	if !strings.Contains(o.Calls(), "[isolate][status][--json][demo]") || !strings.Contains(o.Calls(), "[isolate][denied][--json][demo]") {
		t.Error(o.Calls())
	}
	// Names in the list are chosen by whoever runs code in the site: no control characters, no secrets, and nothing to allow that cannot be passed on.
	o.SetFile("isolate-denied.json", `{"readable":false,"rows":[{"program":"php\u001b[31m","op":"file-read-data","what":"/x/token=RAHASIA123","times":1,"never":false,"offer":["read","/x\ny"]},{"program":"a","op":"x","what":"y","never":true,"offer":["read","/srv"]},{"program":"a","op":"x","what":"y","offer":["all","/srv"]}]}`)
	d = get()
	for _, r := range d.Denied.Rows {
		if r.Offer != nil || strings.Contains(r.Program, "\x1b") || strings.Contains(r.What, "RAHASIA") {
			t.Errorf("%+v", r)
		}
	}
	if d.Denied.Readable {
		t.Error("a log that cannot be read has to be said")
	}
	o.SetFile("server/isolate/isolate.json", strings.Replace(testenv.IsolateRecord, `"on":true`, `"on":false,"done":false`, 1))
	o.SetFile("isolate-status.json", `{"damaged":false,"sites":{"demo":{"state":"failed","why":"","since":0,"trial_until":0,"allow":[],"error":"belum selesai"}}}`)
	asked := strings.Count(o.Calls(), "[isolate][denied]")
	if d = get(); d.State != "failed" || d.Error != "belum selesai" || d.Denied != nil || strings.Count(o.Calls(), "[isolate][denied]") != asked {
		t.Errorf("turning it off was cut short: %+v", d)
	}
	o.SetFile("server/isolate/isolate.json", testenv.IsolateRecord)
	o.SetFile("isolate-status.json", testenv.IsolateStatus)
	o.SetFile("denied-fail", "x")
	if d = get(); d.State != "on" || d.Denied != nil {
		t.Errorf("the state is known although the list is not: %+v", d)
	}
	calls := strings.Count(o.Calls(), "[isolate][denied]")
	for _, state := range []string{`"state":"off","why":""`, `"state":"none","why":"static"`} {
		o.SetFile("isolate-status.json", `{"damaged":false,"sites":{"demo":{`+state+`}}}`)
		if d = get(); d.Denied != nil || d.Allow == nil {
			t.Errorf("%s: %+v", state, d)
		}
	}
	if n := strings.Count(o.Calls(), "[isolate][denied]"); n != calls {
		t.Error("the list was asked for a site that has no box")
	}
	o.SetFile("isolate-status.json", `{"damaged":true,"sites":{}}`)
	if d = get(); d.State != "unknown" {
		t.Errorf("a damaged record is not the same as off: %+v", d)
	}
	o.SetFile("isolate-fail", "x")
	if c, b := o.GetJSON("/api/sites/demo/isolate"); c != 502 || !strings.Contains(b, "err.sites.isolate_read") {
		t.Errorf("%d %s", c, b)
	}
}

func TestWhatASiteWasRefusedIsNotForEverybody(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	o.Stepup()
	for scope, hidden := range map[string]bool{"read": true, "operate": true, "full": false} {
		tok, _ := o.MkToken(scope)
		c, b := o.Bearer("GET", "/api/sites/demo/isolate", "", tok)
		if d := readIsolate(t, b); c != 200 || d.State != "on" || d.Hidden != hidden || (d.Denied == nil) != hidden {
			t.Errorf("token %s: %d %s", scope, c, b)
		}
	}
	if _, err := o.App.Store.DB.Exec("UPDATE users SET role=? WHERE name='admin'", store.RoleViewer); err != nil {
		t.Fatal(err)
	}
	if c, b := o.GetJSON("/api/sites/demo/isolate"); c != 200 || !readIsolate(t, b).Hidden || strings.Contains(b, "/srv/other") {
		t.Errorf("a read-only account: %d %s", c, b)
	}
}

func TestIsolationIsChangedByAJob(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	o.Stepup()
	for _, c := range []struct{ path, body, call, action, detail string }{
		{"/api/sites/api/isolate/on", `{}`, "[isolate][on][api]", "isolate_on", "api"},
		{"/api/sites/api/isolate/on", `{"trial":true}`, "[isolate][on][api][--trial]", "isolate_trial", "api"},
		{"/api/sites/demo/isolate/on", `{"trial":false}`, "[isolate][on][demo]", "isolate_on", "demo"},
		{"/api/sites/demo/isolate/off", `{}`, "[isolate][off][demo]", "isolate_off", "demo"},
		{"/api/sites/demo/isolate/allow", `{"kind":"read","what":"/srv/a b;$(id)"}`, "[isolate][allow][demo][read][/srv/a b;$(id)]", "isolate_allow", "demo read=/srv/a b;$(id)"},
		{"/api/sites/demo/isolate/allow", `{"kind":"port","what":"6379"}`, "[isolate][allow][demo][port][6379]", "isolate_allow", "demo port=6379"},
		{"/api/sites/demo/isolate/revoke", `{"kind":"write","what":"/srv/data"}`, "[isolate][revoke][demo][write][/srv/data]", "isolate_revoke", "demo write=/srv/data"},
	} {
		code, b := o.Post(c.path, c.body)
		if code != 202 {
			t.Errorf("%s %s: %d %s", c.path, c.body, code, b)
			continue
		}
		j := o.WaitJob(testenv.JobID(t, b))
		if j.Status != "ok" || j.Action != c.action+" "+c.detail || !strings.Contains(o.Calls(), "CALL:"+c.call+" ") {
			t.Errorf("%s %s: %+v\n%s", c.path, c.body, j, o.Calls())
		}
		o.App.BG.Wait()
		if _, b := o.GetJSON("/api/audit"); !strings.Contains(b, `"action":"`+c.action+`"`) {
			t.Errorf("%s is not in Activity", c.action)
		}
	}
}

func TestIsolationRefusesBadInputBeforeLab(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	o.Stepup()
	before := o.Calls()
	long := "/" + strings.Repeat("a", 1024)
	for _, act := range []string{"allow", "revoke"} {
		for _, b := range []string{`{}`, `{"kind":"read"}`, `{"kind":"exec","what":"/srv"}`, `{"kind":"READ","what":"/srv"}`, `{"kind":"read","what":"srv"}`, `{"kind":"read","what":"--json"}`, `{"kind":"write","what":"~/x"}`,
			`{"kind":"read","what":"/a\nb"}`, `{"kind":"read","what":"/a/../b"}`, `{"kind":"read","what":"/a/"}`, `{"kind":"read","what":"/a\u0000b"}`, `{"kind":"read","what":"/a\u001b[1m"}`, `{"kind":"read","what":"/a\u202eb"}`, `{"kind":"read","what":"` + long + `"}`,
			`{"kind":"port","what":"0"}`, `{"kind":"port","what":"65536"}`, `{"kind":"port","what":"-1"}`, `{"kind":"port","what":"80 "}`, `{"kind":"port","what":"/srv"}`, `{"kind":"port","what":80}`, `{"kind":"read","what":"/srv","x":1}`} {
			if c, body := o.Post("/api/sites/demo/isolate/"+act, b); c != 400 {
				t.Errorf("%s %s: %d %s", act, b, c, body)
			}
		}
	}
	for path, want := range map[string]int{"/api/sites/home/isolate/on": 400, "/api/sites/home/isolate/off": 400, "/api/sites/nope/isolate/on": 404, "/api/sites/nope/isolate/off": 404} {
		if c, _ := o.Post(path, `{}`); c != want {
			t.Errorf("%s: %d", path, c)
		}
	}
	// From closed back to a trial would open it again without a question.
	if c, b := o.Post("/api/sites/demo/isolate/on", `{"trial":true}`); c != 409 || !strings.Contains(b, "err.sites.isolate_trial") {
		t.Errorf("%d %s", c, b)
	}
	if o.Calls() != before {
		t.Errorf("lab was called: %s", o.Calls()[len(before):])
	}
}

func TestOpeningASiteCanLeaveOutItsIsolation(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	o.Stepup()
	for _, c := range []struct{ path, body, call, detail string }{
		{"/public/on", `{"ttl_min":60,"ack":true}`, "[public][on][demo][--ttl][60]", "demo ttl=60m"},
		{"/public/on", `{"ttl_min":60,"ack":true,"isolate":true}`, "[public][on][demo][--ttl][60]", "demo ttl=60m"},
		{"/public/on", `{"ttl_min":60,"ack":true,"isolate":false}`, "[public][on][demo][--ttl][60][--no-isolate]", "demo ttl=60m isolate=off"},
		{"/public/fixed", `{"host":"toko","ack":true}`, "[public][fixed][demo][--host][toko]", "demo host=toko"},
		{"/public/fixed", `{"host":"toko","ack":true,"isolate":false}`, "[public][fixed][demo][--host][toko][--no-isolate]", "demo host=toko isolate=off"},
	} {
		before := len(o.Calls())
		code, b := o.Post("/api/sites/demo"+c.path, c.body)
		if got := o.Calls()[before:]; code != 200 || !strings.Contains(got, "CALL:"+c.call+" ") {
			t.Errorf("%s %s: %d %s %s", c.path, c.body, code, b, got)
		}
		if _, b := o.GetJSON("/api/audit"); !strings.Contains(b, `"detail":"`+c.detail+` -\u003e ok"`) {
			t.Errorf("not in Activity: %s", c.detail)
		}
	}
}

// ---------- in the background ----------

func boxRecord(until int64) string {
	return strings.Replace(testenv.IsolateRecord, `"trial_until":0`, fmt.Sprintf(`"trial_until":%d`, until), 1)
}

func TestNothingRunsWithoutAnIsolatedSite(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	for _, record := range []string{"", strings.Replace(testenv.IsolateRecord, `"on":true`, `"on":false`, 1), damagedBox} {
		o.SetFile("server/isolate/isolate.json", record)
		for range 3 {
			o.Advance(10 * time.Minute)
			overview.IsolateTick(o.App, o.Now())
		}
	}
	if o.Calls() != "" {
		t.Error(o.Calls())
	}
}

func TestRefusalsAreSavedEveryFiveMinutes(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	for range 31 { // ten minutes
		overview.IsolateTick(o.App, o.Now())
		o.Advance(20 * time.Second)
	}
	if n := strings.Count(o.Calls(), "[isolate][_collect]"); n != 3 {
		t.Errorf("%d times", n)
	}
	if n := strings.Count(o.Calls(), "[isolate][status]"); n != 11 {
		t.Errorf("looked %d times", n)
	}
	if strings.Contains(o.Calls(), "_renew") {
		t.Error("there is no trial")
	}
}

func isolateAlerts(o interface {
	Advance(time.Duration)
}, a *core.App) map[string]overview.Alert {
	o.Advance(overview.AlertsTTL + time.Second)
	l, _ := overview.CurrentAlerts(a)
	out := map[string]overview.Alert{}
	for _, x := range l {
		if strings.HasPrefix(x.Code, "isolate.") || strings.HasPrefix(x.ID, "site-") {
			out[x.ID] = x
		}
	}
	return out
}

func TestTheEndOfATrialIsToldOnce(t *testing.T) {
	n, _, _, _, env := setupNotify(t, "bad")
	app := testenv.AppOf(env)
	o := env.(interface {
		Now() time.Time
		Advance(time.Duration)
		Calls() string
		SetFile(rel, body string)
		Isolate()
	})
	o.Isolate()
	renews := func() int { return strings.Count(o.Calls(), "[isolate][_renew]") }
	tick := func(d time.Duration) { o.Advance(d); overview.IsolateTick(app, o.Now()) }
	until := o.Now().Add(time.Hour).Unix()
	o.SetFile("server/isolate/isolate.json", boxRecord(until))
	tick(0)
	tick(59 * time.Minute)
	if renews() != 0 || n.f.n() != 0 {
		t.Fatalf("the trial still runs: %d, %d messages", renews(), n.f.n())
	}
	tick(2 * time.Minute) // this lab does not end it: the record stays the same
	tick(time.Minute)
	if renews() != 1 || n.f.n() != 0 || len(isolateAlerts(o, app)) != 0 {
		t.Errorf("not over yet, and not tried again at once: %d, %d messages", renews(), n.f.n())
	}
	tick(5 * time.Minute)
	if renews() != 2 {
		t.Errorf("tried again later: %d", renews())
	}
	n.f.setCode(500)
	o.SetFile("server/isolate/isolate.json", testenv.IsolateRecord)
	tick(time.Minute)
	tick(time.Minute)
	if n.f.n() != 1 {
		t.Errorf("a message that did not go out waits: %d", n.f.n())
	}
	n.f.setCode(200)
	tick(6 * time.Minute)
	tick(6 * time.Minute)
	if m := n.f.last(); n.f.n() != 2 || !strings.Contains(m.Title, "percobaan isolasi demo selesai") {
		t.Errorf("one message: %d %+v", n.f.n(), m)
	}
	if a := isolateAlerts(o, app)["isolate-trial-demo"]; a.Link != "#/website/demo/publik" || a.Args["name"] != "demo" {
		t.Errorf("%+v", a)
	}
	tick(25 * time.Hour)
	if got := isolateAlerts(o, app); len(got) != 0 || n.f.n() != 2 {
		t.Errorf("after a day: %+v, %d messages", got, n.f.n())
	}

	// The owner ends the next one before its time, and turns the isolation off during the one after that.
	for _, record := range []string{testenv.IsolateRecord, ""} {
		o.SetFile("server/isolate/isolate.json", boxRecord(o.Now().Add(time.Hour).Unix()))
		tick(time.Minute)
		o.SetFile("server/isolate/isolate.json", record)
		tick(time.Minute)
		tick(2 * time.Hour)
		if n.f.n() != 2 || len(isolateAlerts(o, app)) != 0 {
			t.Errorf("that is no news: %d messages", n.f.n())
		}
	}
}

func TestATrialThatEndedWhileThePanelWasOffIsRenewed(t *testing.T) {
	o := testenv.NewIsolateEnv(t)
	o.SetFile("server/isolate/isolate.json", boxRecord(o.Now().Unix()-3600))
	o.SetFile("isolate-renewed.json", testenv.IsolateRecord)
	overview.IsolateTick(o.App, o.Now())
	overview.IsolateTick(o.App, o.Now())
	if n := strings.Count(o.Calls(), "[isolate][_renew]"); n != 1 {
		t.Errorf("%d times", n)
	}
	if a := isolateAlerts(o, o.App)["isolate-trial-demo"]; a.Code != "isolate.trial" {
		t.Errorf("%+v", a)
	}
}

func TestAnIsolatedSiteThatIsDownIsToldOnce(t *testing.T) {
	n, tick, _, _, env := setupNotify(t, "bad")
	app := testenv.AppOf(env)
	o := env.(interface {
		Now() time.Time
		Advance(time.Duration)
		SetFile(rel, body string)
		Isolate()
	})
	o.Isolate()
	minute := func(k int) {
		for range k {
			overview.IsolateTick(app, o.Now())
			tick(50) // a minute later
		}
	}
	minute(2)
	was := n.f.n()
	down := strings.Replace(testenv.IsolateStatus, `"state":"on"`, `"state":"failed","error":"PHP situs ini tidak menjawab: /Users/someuser/rahasia"`, 1)
	o.SetFile("isolate-status.json", down)
	minute(1)
	if len(isolateAlerts(o, app)) != 0 {
		t.Error("one look is not enough: it may be starting again")
	}
	o.SetFile("isolate-status.json", testenv.IsolateStatus)
	minute(1)
	o.SetFile("isolate-status.json", down)
	minute(4)
	a := isolateAlerts(o, app)["site-demo"]
	if a.Code != "isolate.down" || a.Level != "bad" || a.Link != "#/website/demo/publik" || strings.Contains(a.Detail, "rahasia") {
		t.Fatalf("%+v", a)
	}
	if m := n.f.last(); n.f.n() != was+1 || !strings.Contains(m.Title, "Isolasi situs demo.lab bermasalah") || strings.Contains(m.Body, "rahasia") {
		t.Errorf("%d messages, %+v", n.f.n()-was, m)
	}
	for range 5 {
		o.Advance(5 * time.Hour)
		minute(1)
	}
	if n.f.n() != was+1 {
		t.Errorf("it was told %d times", n.f.n()-was)
	}
	o.SetFile("isolate-fail", "x")
	minute(3)
	if isolateAlerts(o, app)["site-demo"].Code != "isolate.down" {
		t.Error("a state that cannot be read is not a recovery")
	}
	o.SetFile("isolate-fail", "")
	o.SetFile("isolate-status.json", testenv.IsolateStatus)
	minute(3)
	if len(isolateAlerts(o, app)) != 0 || n.f.n() != was+2 {
		t.Errorf("running again: %+v, %d messages", isolateAlerts(o, app), n.f.n()-was)
	}
}
