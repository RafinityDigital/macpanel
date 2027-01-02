package server_test

import (
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// operatorOf makes an account with the role Manager for these sites and gives their session, and the one of the admin. The password was just entered, unless a test takes that away.
func operatorOf(t *testing.T, st *store.Store, now time.Time, sites ...string) (cookie, csrf string) {
	t.Helper()
	st.CreateAccount("budi", "x", []byte("x"), store.RoleViewer, 1)
	if err := st.SetRoleAccess("budi", store.RoleRef{Kind: store.RoleOperator, ID: 1}, store.Access{Sites: sites}); err != nil {
		t.Fatal(err)
	}
	if _, err := st.DB.Exec("UPDATE users SET must_change=0"); err != nil {
		t.Fatal(err)
	}
	tok, ss := st.NewSession(st.GetUser("budi").ID, "full", now)
	st.SetStepUp(st.GetSession(tok, now, 0).ID, now.Add(time.Hour))
	return tok, ss.CSRF
}

const (
	keepsKind   = "err.sites.operator_kind"
	keepsPlace  = "err.sites.operator_place"
	keepsDomain = "err.sites.operator_domain"
)

// twoProjects: demo serves Developer/proj/public. Developer/proj/dist is another served folder of the same project, Developer/lain belongs to somebody else.
func twoProjects(o interface{ SetFile(string, string) }) {
	o.SetFile("Developer/proj/package.json", "{}")
	o.SetFile("Developer/proj/dist/index.html", "<p>")
	o.SetFile("Developer/lain/public/index.php", "<?php")
	o.SetFile("Developer/lain/.env", "APP_KEY=x\n")
}

func TestOperatorSettingsKeepKindFolderAndPort(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	twoProjects(o)
	admin, adminCsrf := o.Cookie, o.Csrf
	o.Cookie, o.Csrf = operatorOf(t, o.App.Store, o.Now(), "demo", "api")
	php := testenv.WithExtra(o.GoodModel("php"), `"replace":true`)
	proxy := strings.Replace(o.GoodModel("proxy"), "3001", "3000", 1) // what api.conf has
	refused := []struct{ why, site, model, code string }{
		{"the folder of another project", "demo", strings.Replace(php, "/proj/public", "/lain/public", 1), keepsPlace},
		{"another kind", "demo", testenv.WithExtra(o.GoodModel("statis"), `"replace":true`), keepsKind},
		{"a port instead of a folder", "demo", testenv.WithExtra(o.GoodModel("proxy"), `"replace":true`), keepsKind},
		{"another port", "api", o.GoodModel("proxy"), keepsPlace},
		{"a folder instead of a port", "api", o.GoodModel("php"), keepsKind},
	}
	for _, x := range refused {
		before, calls := o.SiteConf(x.site), o.Calls()
		if c, b := o.Settings(x.site, x.model); c != 403 || !strings.Contains(b, x.code) {
			t.Errorf("%s: %d %s", x.why, c, b)
		}
		if o.SiteConf(x.site) != before || o.Calls() != calls {
			t.Errorf("%s: something was changed", x.why)
		}
	}
	for _, x := range []struct{ why, site, model string }{
		{"the other settings", "demo", php},
		{"another PHP version", "demo", strings.Replace(php, `"8.4"`, `"8.5"`, 1)},
		{"another folder of the same project", "demo", strings.Replace(php, "/proj/public", "/proj/dist", 1)},
		{"the same port", "api", proxy},
	} {
		if c, b := o.Settings(x.site, x.model); c != 200 {
			t.Errorf("%s: %d %s", x.why, c, b)
		}
	}
	o.Cookie, o.Csrf = admin, adminCsrf
	o.Stepup()
	for _, x := range refused {
		if c, b := o.Settings(x.site, testenv.WithExtra(strings.Replace(x.model, `,"replace":true`, "", 1), `"replace":true`)); c != 200 {
			t.Errorf("an admin may still do that, %s: %d %s", x.why, c, b)
		}
	}
}

// editable is a config for demo that passes every other rule; more goes into its HTTPS block.
func editable(a *core.App, names, more string) string {
	guard := "    include " + a.NginxDir + "/snippets/tailnet_only.conf;\n"
	return "server {\n    listen 80;\n    server_name demo.lab" + names + ";\n" + guard + "    return 301 https://$host$request_uri;\n}\nserver {\n    listen 443 ssl;\n    server_name demo.lab" + names + ";\n" + guard +
		"    ssl_certificate " + a.CertDir + "/demo.lab.pem;\n    ssl_certificate_key " + a.CertDir + "/demo.lab-key.pem;\n" + more + "}\n"
}

func TestOperatorConfigKeepsEveryFolderAndPort(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	twoProjects(o)
	o.SetFile("Developer/proj/docs/index.html", "<p>")
	www := o.App.Wwwroot
	own := "    root " + www + "/proj/public;\n"
	php := "    location ~ \\.php$ {\n        fastcgi_pass unix:/opt/homebrew/var/run/php-fpm-dev-8.4.sock;\n        fastcgi_param SCRIPT_FILENAME $realpath_root$fastcgi_script_name;\n    }\n"
	api := "    location /api/ { proxy_pass http://127.0.0.1:3000; }\n"
	docs := "    location /docs/ {\n        root " + www + "/proj/docs;\n    }\n"
	now := editable(o.App, "", own+docs+api)
	admin, adminCsrf := o.Cookie, o.Csrf
	opCookie, opCsrf := operatorOf(t, o.App.Store, o.Now(), "demo")

	refused := []struct{ why, more, code string }{
		{"the main folder", "    root " + www + "/lain/public;\n" + api, keepsPlace},
		{"a folder in a location", own + api + "    location /x/ {\n        root " + www + "/lain;\n    }\n", keepsPlace},
		{"a folder in a location in a location", own + api + "    location /x/ {\n        location /x/y/ {\n            root " + www + "/lain;\n        }\n    }\n", keepsPlace},
		{"a folder in quotes", own + api + "    location /x/ { root \"" + www + "/lain\"; }\n", keepsPlace},
		{"a port in a location", own + api + "    location /x/ { proxy_pass http://127.0.0.1:3999/; }\n", keepsPlace},
		// What MacPanel and `macpanel` take for the folder of a site is the first line that looks like one, also in a text or a remark.
		{"a folder in a text", "    add_header X-Note \"\n root " + www + "/lain/public;\n\";\n" + own + api, keepsPlace},
		{"a folder behind a remark", "    # catatan\r root " + www + "/lain/public;\n" + own + api, keepsPlace},
		{"a port in a remark", "    # proxy_pass http://127.0.0.1:3999\n" + own + api, keepsPlace},
		{"another folder first", docs + own + api, keepsPlace},
		{"another folder first for `macpanel`", "    root " + www + "/proj/public ;\n" + docs + api, keepsPlace},
		{"another kind", own + php, keepsKind},
	}
	for _, x := range refused {
		o.SetFile("sites/demo.conf", now)
		want := editable(o.App, "", x.more)
		o.Cookie, o.Csrf = opCookie, opCsrf
		calls := o.Calls()
		if c, b := o.RawEdit("demo", want); c != 403 || !strings.Contains(b, x.code) {
			t.Errorf("%s: %d %s", x.why, c, b)
		}
		if o.SiteConf("demo") != now || o.Calls() != calls {
			t.Errorf("%s: something was changed", x.why)
		}
		o.Cookie, o.Csrf = admin, adminCsrf
		o.Stepup()
		if c, b := o.RawEdit("demo", want); c != 200 {
			t.Errorf("an admin may still do that, %s: %d %s", x.why, c, b)
		}
	}

	o.Cookie, o.Csrf = opCookie, opCsrf
	o.SetFile("sites/demo.conf", now)
	for why, more := range map[string]string{
		"a header and less":          "    add_header X-A b;\n" + own + docs + api,
		"another folder of its own":  "    root " + www + "/proj/dist;\n" + docs + api,
		"the same port, another way": own + docs + "    location /v2/ { proxy_pass http://127.0.0.1:3000/v2/; }\n",
	} {
		if c, b := o.RawEdit("demo", editable(o.App, "", more)); c != 200 {
			t.Errorf("%s: %d %s", why, c, b)
		}
		o.SetFile("sites/demo.conf", now)
	}
	// The PHP version is for the operator to choose.
	o.SetFile("sites/demo.conf", editable(o.App, "", own+php))
	if c, b := o.RawEdit("demo", editable(o.App, "", own+strings.Replace(php, "8.4", "8.5", 1))); c != 200 {
		t.Errorf("another PHP version: %d %s", c, b)
	}
}

// The folder of an Apache site is in its vhost; a root in the nginx config would count instead of it.
func TestOperatorOfAnApacheSiteKeepsItsFolder(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	twoProjects(o)
	www, to := o.App.Wwwroot, "    location / { proxy_pass http://127.0.0.1:8080; }\n"
	o.SetFile("apache/sites/demo.conf", "<VirtualHost 127.0.0.1:8080>\n    DocumentRoot \""+www+"/proj/public\"\n</VirtualHost>\n")
	now := editable(o.App, "", to)
	o.SetFile("sites/demo.conf", now)
	o.Cookie, o.Csrf = operatorOf(t, o.App.Store, o.Now(), "demo")
	if c, b := o.RawEdit("demo", editable(o.App, "", "    root "+www+"/lain/public;\n"+to)); c != 403 || !strings.Contains(b, keepsPlace) || o.SiteConf("demo") != now {
		t.Errorf("%d %s", c, b)
	}
	if c, b := o.RawEdit("demo", editable(o.App, "", "    root "+www+"/proj/public;\n"+to)); c != 200 {
		t.Errorf("its own folder: %d %s", c, b)
	}
}

func TestOperatorRestoresOnlyVersionsOfTheSamePlace(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	twoProjects(o)
	st := o.App.Store
	conf := func(names, folder, more string) string {
		return editable(o.App, names, "    root "+o.App.Wwwroot+folder+";\n"+more)
	}
	now := conf("", "/proj/public", "")
	o.SetFile("sites/demo.conf", now)
	o.Cookie, o.Csrf = operatorOf(t, st, o.Now(), "demo")
	restore := func(content string) (int, string) {
		st.AddVersion("demo", "admin", content, "lama", o.Now())
		return o.Post("/api/sites/demo/restore", fmt.Sprintf(`{"id":%d}`, st.Versions("demo")[0].ID))
	}
	for content, code := range map[string]string{
		conf("", "/lain/public", ""): keepsPlace,
		conf("", "/proj/public", "    location /x/ { proxy_pass http://127.0.0.1:3999; }\n"): keepsKind,
		conf(" toko.example.com", "/proj/public", ""):                                        keepsDomain,
	} {
		if c, b := restore(content); c != 403 || !strings.Contains(b, code) {
			t.Errorf("want %s: %d %s", code, c, b)
		}
		if o.SiteConf("demo") != now {
			t.Fatal("the config was changed")
		}
	}
	if c, b := restore(conf("", "/proj/dist", "    charset utf-8;\n")); c != 200 {
		t.Errorf("a version of the same project: %d %s", c, b)
	}
}

func TestOnlyAnAdminAddsADomainOutsideTheLocalSuffix(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	admin, adminCsrf := o.Cookie, o.Csrf
	opCookie, opCsrf := operatorOf(t, o.App.Store, o.Now(), "demo")
	with := func(size int, names ...string) string {
		m := strings.Replace(o.GoodModel("php"), `"max_body_mb":64`, fmt.Sprintf(`"max_body_mb":%d`, size), 1)
		return testenv.WithExtra(m, `"replace":true,"public_ack":true,"aliases":["`+strings.Join(names, `","`)+`"]`)
	}
	o.Cookie, o.Csrf = opCookie, opCsrf
	before, calls := o.SiteConf("demo"), o.Calls()
	if c, b := o.Settings("demo", with(64, "www-demo.lab", "toko.example.com")); c != 403 || !strings.Contains(b, keepsDomain) || !strings.Contains(b, "toko.example.com") {
		t.Errorf("settings: %d %s", c, b)
	}
	if o.SiteConf("demo") != before || o.Calls() != calls { // not even a certificate
		t.Error("something was changed")
	}
	if c, b := o.Settings("demo", with(64, "www-demo.lab")); c != 200 {
		t.Errorf("a local name: %d %s", c, b)
	}
	conf := o.SiteConf("demo")
	for _, name := range []string{"toko.example.com", `"toko.example.com"`} {
		if c, b := o.RawEdit("demo", strings.Replace(conf, "server_name demo.lab www-demo.lab", "server_name demo.lab "+name+" www-demo.lab", 1)); c != 403 || !strings.Contains(b, keepsDomain) {
			t.Errorf("config editor, %s: %d %s", name, c, b)
		}
	}
	o.Cookie, o.Csrf = admin, adminCsrf
	if c, b := o.Settings("demo", with(64, "toko.example.com")); c != 200 {
		t.Fatalf("an admin: %d %s", c, b)
	}
	o.Cookie, o.Csrf = opCookie, opCsrf
	if c, b := o.Settings("demo", with(65, "toko.example.com", "www-demo.lab")); c != 200 {
		t.Errorf("what the admin added stays while the operator saves something else: %d %s", c, b)
	}
	if c, b := o.Settings("demo", with(65, "toko.example.com", "lain.example.com")); c != 403 || !strings.Contains(b, "lain.example.com") {
		t.Errorf("a second one: %d %s", c, b)
	}
	if c, b := o.Settings("demo", with(65, "www-demo.lab")); c != 200 {
		t.Errorf("taking it off: %d %s", c, b)
	}
}

// The refusal comes first: nobody is asked for a password for something they may not do.
func TestOperatorIsRefusedBeforeThePassword(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	twoProjects(o)
	own, other := editable(o.App, "", "    root "+o.App.Wwwroot+"/proj/public;\n"), editable(o.App, "", "    root "+o.App.Wwwroot+"/lain/public;\n")
	o.SetFile("sites/demo.conf", own)
	o.App.Store.AddVersion("demo", "admin", other, "lama", o.Now())
	id := o.App.Store.Versions("demo")[0].ID
	o.Cookie, o.Csrf = operatorOf(t, o.App.Store, o.Now(), "demo")
	o.App.Store.SetStepUp(o.App.Store.GetSession(o.Cookie, o.Now(), 0).ID, o.Now().Add(-time.Hour))
	if c, b := o.RawEdit("demo", other); c != 403 || !strings.Contains(b, keepsPlace) {
		t.Errorf("config editor: %d %s", c, b)
	}
	if c, b := o.Post("/api/sites/demo/restore", fmt.Sprintf(`{"id":%d}`, id)); c != 403 || !strings.Contains(b, keepsPlace) {
		t.Errorf("restore: %d %s", c, b)
	}
}
