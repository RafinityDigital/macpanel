package server_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// The site matrix on the panel side: every kind of site exactly as addsite.sh writes it. cli/tests/test_site_matrix.py keeps the examples the same.

type siteEnv interface {
	Post(path, body string) (int, string)
	GetJSON(path string) (int, string)
	SiteConf(name string) string
	Calls() string
	Stepup()
}

const goldenSites = "../../cli/tests/golden/sites/"

// putSite installs the example config of the given kind as the site `toko` in the test environment.
func putSite(t *testing.T, o any, home, kind string) {
	t.Helper()
	a := testenv.AppOf(o)
	b, err := os.ReadFile(goldenSites + kind + ".conf")
	if err != nil {
		t.Fatal(err)
	}
	r := strings.NewReplacer("{NGINX}", a.NginxDir, "{CERTS}", a.CertDir, "{PROJECT}", filepath.Join(home, "Developer/proj"), "{BREW}", "/opt/homebrew")
	conf, vhost, _ := strings.Cut(r.Replace(string(b)), "=== vhost\n")
	os.MkdirAll(a.ApacheDir, 0o755)
	os.MkdirAll(filepath.Join(a.NginxDir, "snippets"), 0o755)
	for _, f := range []string{"nginx.conf", "snippets/proxy.conf"} {
		src, err := os.ReadFile("../../nginx/" + f)
		if err != nil {
			t.Fatal(err)
		}
		os.WriteFile(filepath.Join(a.NginxDir, f), src, 0o644)
	}
	os.WriteFile(a.SiteFile("toko"), []byte(conf), 0o644)
	if vhost != "" {
		os.WriteFile(filepath.Join(a.ApacheDir, "toko.conf"), []byte(vhost), 0o644)
	}
}

type settingsOut struct {
	Kind  string
	Model *sites.Model
}

func siteSettings(t *testing.T, o siteEnv, name string) settingsOut {
	t.Helper()
	c, b := o.GetJSON("/api/sites/" + name + "/settings")
	var s settingsOut
	if c != 200 || json.Unmarshal([]byte(b), &s) != nil {
		t.Fatalf("settings %s: %d %s", name, c, b)
	}
	return s
}

func saveModel(o siteEnv, name string, m *sites.Model, replace bool) (int, string) {
	b, _ := json.Marshal(m)
	if replace {
		b = append([]byte(`{"replace":true,`), b[1:]...)
	}
	return o.Post("/api/sites/"+name+"/settings", string(b))
}

// The form must show the values IN EFFECT, and saving it without changing anything must not change how the site behaves. WordPress used to show as "laravel"
// (save = 404 for wp-login.php and wp-admin), a proxy as 10 MB and 120 seconds (in effect: 100 MB and 300 seconds).
func TestSavingUnchangedSettingsKeepsEveryKindWorking(t *testing.T) {
	for kind, want := range map[string]struct {
		mode, preset  string
		body, timeout int
		has, hasNot   []string
	}{
		"proxy":  {"proxy", "", 100, 300, []string{"client_max_body_size 100m;", "proxy_read_timeout 300s;", "proxy_pass http://127.0.0.1:3000;"}, []string{`location ~ /\.`}},
		"statis": {"statis", "static", 100, 120, []string{"try_files $uri $uri/ =404;", `location ~ /\.(?!well-known) { return 404; }`}, nil},
		"php":    {"php", "laravel", 64, 120, []string{`location ~ ^/index\.php(/|$) {`, `location ~ \.php$ { return 404; }`, "client_max_body_size 64m;"}, nil},
		"wordpress": {"php", "wordpress", 64, 120, []string{"location ~ \\.php$ {\n        try_files $uri =404;", "/index.php?$args", "fastcgi_read_timeout 120s;"},
			[]string{`location ~ \.php$ { return 404; }`}},
	} {
		t.Run(kind, func(t *testing.T) {
			o := testenv.NewSiteEnv(t)
			putSite(t, o, o.Home, kind)
			s := siteSettings(t, o, "toko")
			if s.Kind != "legacy" || s.Model == nil || s.Model.Mode != want.mode || s.Model.Preset != want.preset || s.Model.MaxBody != want.body || s.Model.ReadTimeout != want.timeout || !s.Model.ForceHTTPS {
				t.Fatalf("the form does not show the config in effect: %s %+v", s.Kind, s.Model)
			}
			if c, b := saveModel(o, "toko", s.Model, false); c != 200 {
				t.Fatalf("save: %d %s", c, b)
			}
			conf := o.SiteConf("toko")
			for _, x := range want.has {
				if !strings.Contains(conf, x) {
					t.Errorf("gone after saving: %q\n%s", x, conf)
				}
			}
			for _, x := range want.hasNot {
				if strings.Contains(conf, x) {
					t.Errorf("must not be there: %q", x)
				}
			}
			if s = siteSettings(t, o, "toko"); s.Kind != "template" {
				t.Errorf("after saving it should be recognized as made by the panel: %s", s.Kind)
			}
		})
	}
}

// A config that contains something outside the form must not be overwritten silently: a site from `macpanel site add` that was edited by hand (or has a wildcard)
// used to count as plain, and one save threw the edits away.
func TestHandEditedSitesNeedConsentBeforeTheFormOverwritesThem(t *testing.T) {
	for name, edit := range map[string][2]string{
		"extra location":     {"    location / {", "    location /ws { proxy_pass http://127.0.0.1:3001; }\n    location / {"},
		"header":             {"    location / {", "    add_header X-Frame-Options DENY;\n    location / {"},
		"rewrite":            {"    location / {", "    rewrite ^/lama$ /baru permanent;\n    location / {"},
		"basic auth":         {"    location / {", "    auth_basic \"Restricted\";\n    location / {"},
		"wildcard":           {"server_name toko.lab;", "server_name toko.lab *.toko.lab;"},
		"proxy to a subpath": {"proxy_pass http://127.0.0.1:3000;", "proxy_pass http://127.0.0.1:3000/app/;"},
		"header inside /":    {"proxy_pass http://127.0.0.1:3000;", "proxy_pass http://127.0.0.1:3000;\n        proxy_set_header X-A b;"},
	} {
		t.Run(name, func(t *testing.T) {
			o := testenv.NewSiteEnv(t)
			putSite(t, o, o.Home, "proxy")
			a := testenv.AppOf(o)
			edited := strings.ReplaceAll(o.SiteConf("toko"), edit[0], edit[1])
			os.WriteFile(a.SiteFile("toko"), []byte(edited), 0o644)
			s := siteSettings(t, o, "toko")
			if s.Kind != "custom" || s.Model == nil {
				t.Fatalf("should be recognized as edited by hand, with the form values filled in: %+v", s)
			}
			if c, b := saveModel(o, "toko", s.Model, false); c != 409 || o.SiteConf("toko") != edited {
				t.Fatalf("without consent: %d %s", c, b)
			}
			if c, b := saveModel(o, "toko", s.Model, true); c != 200 {
				t.Fatalf("with consent: %d %s", c, b)
			}
		})
	}
	// Extra domains that the form can represent are read as well, not lost.
	o := testenv.NewSiteEnv(t)
	putSite(t, o, o.Home, "php")
	a := testenv.AppOf(o)
	os.WriteFile(a.SiteFile("toko"), []byte(strings.ReplaceAll(o.SiteConf("toko"), "server_name toko.lab;", "server_name toko.lab www.lab;")), 0o644)
	if s := siteSettings(t, o, "toko"); s.Kind != "legacy" || strings.Join(s.Model.Aliases, ",") != "www.lab" {
		t.Errorf("extra domains: %+v", s)
	}
}

// Once a config made by the panel was edited by hand, the form used to be gone forever (model null) although the server and the UI have an "overwrite" path.
func TestEditedPanelConfigCanReturnToTheForm(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	putSite(t, o, o.Home, "php")
	s := siteSettings(t, o, "toko")
	s.Model.Gzip = true
	if c, b := saveModel(o, "toko", s.Model, false); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	a := testenv.AppOf(o)
	os.WriteFile(a.SiteFile("toko"), []byte(strings.ReplaceAll(o.SiteConf("toko"), "php-fpm-dev-8.4", "php-fpm-dev-8.5")+"# manual\n"), 0o644)
	s = siteSettings(t, o, "toko")
	if s.Kind != "custom" || s.Model == nil || !s.Model.Gzip || s.Model.PHP != "8.5" {
		t.Fatalf("the form values should come from the config in effect: %+v", s)
	}
	if c, _ := saveModel(o, "toko", s.Model, false); c != 409 {
		t.Fatalf("should give 409 without consent: %d", c)
	}
	if c, b := saveModel(o, "toko", s.Model, true); c != 200 || !strings.Contains(o.SiteConf("toko"), "php-fpm-dev-8.5.sock") {
		t.Fatalf("%d %s", c, b)
	}
}

// A proxy site saved by an earlier panel version contains the rule for hidden files; it is still "made by the panel", not "edited manually".
func TestProxyConfigFromEarlierPanelIsStillOurs(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	o.Stepup() // another port
	o.Post("/api/sites/api/settings", o.GoodModel("proxy"))
	conf := o.SiteConf("api")
	old := strings.Replace(conf, "    location / {", "    location ~ /\\.(?!well-known) { return 404; }\n    location / {", 1)
	if old == conf {
		t.Fatal("the example did not change")
	}
	os.WriteFile(testenv.AppOf(o).SiteFile("api"), []byte(old), 0o644)
	if s := siteSettings(t, o, "api"); s.Kind != "template" {
		t.Fatalf("%+v", s)
	}
}

// An Apache site: the form does not represent it (documentation: not available yet). The form used to show it as "PHP" and every save was rejected.
func TestApacheSiteIsReadableButNotOfferedAForm(t *testing.T) {
	for _, kind := range []string{"apache", "apache-php"} {
		t.Run(kind, func(t *testing.T) {
			o := testenv.NewSiteEnv(t)
			putSite(t, o, o.Home, kind)
			if s := siteSettings(t, o, "toko"); s.Kind != "kustom" || s.Model != nil {
				t.Errorf("%+v", s)
			}
			a := testenv.AppOf(o)
			row := func() string {
				_, b := o.GetJSON("/api/sites")
				i := strings.Index(b, `"name":"toko"`)
				return b[i : i+strings.Index(b[i:], "}")]
			}
			active := row()
			if !strings.Contains(active, `"mode":"apache"`) || !strings.Contains(active, "Developer/proj") || strings.Contains(active, `"php":"8.4"`) != (kind == "apache-php") {
				t.Errorf("list: %s", active)
			}
			os.WriteFile(filepath.Join(o.Home, "Developer/proj/.env"), []byte("A=1\n"), 0o600)
			o.Stepup()
			if c, b := o.GetJSON("/api/sites/toko/env"); c != 200 || !strings.Contains(b, `"A=1\n"`) {
				t.Errorf(".env of an Apache site: %d %s", c, b)
			}
			os.Rename(a.SiteFile("toko"), a.SiteFile("toko")+".disabled")
			paused := strings.Split(row(), `"enabled"`)[0]
			if paused != strings.Split(active, `"enabled"`)[0] {
				t.Errorf("a paused site should show the same:\n%s\n%s", active, paused)
			}
		})
	}
}

func TestSitesOnFuturePHPSeriesAreRecognised(t *testing.T) {
	for _, v := range []string{"8.10", "9.0"} {
		o := testenv.NewSiteEnv(t)
		putSite(t, o, o.Home, "php")
		a := testenv.AppOf(o)
		os.WriteFile(a.SiteFile("toko"), []byte(strings.ReplaceAll(o.SiteConf("toko"), "dev-8.4", "dev-"+v)), 0o644)
		if s := siteSettings(t, o, "toko"); s.Model == nil || s.Model.Mode != "php" || s.Model.PHP != v {
			t.Errorf("PHP %s: %+v", v, s)
		}
	}
}

// Basic auth turned on through the config editor is in effect too: the panel used to show it as "off" and allowed its last user to be deleted, so that nobody
// could get in anymore.
func TestBasicAuthFromTheConfigEditorIsRecognised(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	putSite(t, o, o.Home, "statis")
	a := testenv.AppOf(o)
	o.Stepup()
	if c, b := o.Post("/api/sites/toko/auth/users", `{"user":"tim","password":"kata-sandi-1"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	for arg, want := range map[string]bool{`"Restricted"`: true, "Restricted": true, "off": false, `"off"`: false} {
		os.WriteFile(a.SiteFile("toko"), []byte(strings.Replace(o.SiteConf("toko"), "    location / {", "    auth_basic "+arg+";\n    location / {", 1)), 0o644)
		if _, b := o.GetJSON("/api/sites/toko/auth"); strings.Contains(b, `"enabled":true`) != want {
			t.Errorf("auth_basic %s: %s", arg, b)
		}
		if want {
			if c, _ := o.Post("/api/sites/toko/auth/users/tim/remove", `{}`); c != 400 {
				t.Errorf("the last user was deleted while basic auth is on: %d", c)
			}
		}
		putSite(t, o, o.Home, "statis")
	}
}

func TestCertificateNoteNamesTheSuffixInUse(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	o.App.TLD = "test"
	testenv.WriteCert(t, o.App.CertDir, "demo.test", time.Now().Add(48*time.Hour))
	if _, b := o.GetJSON("/api/sites/demo/ssl"); strings.Contains(b, ".lab") || !strings.Contains(b, "domain .test") {
		t.Error(b)
	}
}

// An `addsite.sh --wildcard` site (multi-tenant) used to be impossible to edit: the policy refused the *.toko.lab that this very command writes.
func TestWildcardSiteCanBeEdited(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	o.Stepup()
	putSite(t, o, o.Home, "php")
	a := testenv.AppOf(o)
	wild := strings.ReplaceAll(o.SiteConf("toko"), "server_name toko.lab;", "server_name toko.lab *.toko.lab;")
	os.WriteFile(a.SiteFile("toko"), []byte(wild), 0o644)
	if c, b := o.RawEdit("toko", wild+"# catatan\n"); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	for _, bad := range []string{"*.lab", "*.lain.lab", "*.a.toko.lab", "*toko.lab"} {
		if c, _ := o.RawEdit("toko", strings.ReplaceAll(wild, "*.toko.lab", bad)); c != 400 {
			t.Errorf("%s: %d", bad, c)
		}
	}
}
