package server_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// The log of a site keeps no passwords and keys that stand in an address: `macpanel waf` defines a format for that in guard/logs.conf.
func TestTheLogOfASiteGetsTheFormatWithoutSecrets(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	plain, with := "access_log "+o.App.LogDir+"/demo.log;", "access_log "+o.App.LogDir+"/demo.log macpanel_site;"
	save := func() string {
		t.Helper()
		if c, b := o.Post("/api/sites/demo/settings", o.GoodModel("php")); c != 200 {
			t.Fatalf("%d %s", c, b)
		}
		return o.SiteConf("demo")
	}
	kind := func() string {
		t.Helper()
		b := o.Do("GET", "/api/sites/demo/settings", "", o.Cookie, "", nil).Body.String()
		if !strings.Contains(b, `"kind":"template"`) {
			return "edited by hand"
		}
		return "template"
	}

	if conf := save(); !strings.Contains(conf, plain) {
		t.Fatalf("nginx refuses a format that is not defined yet:\n%s", conf)
	}
	guard := filepath.Join(o.App.NginxDir, "guard")
	if err := os.MkdirAll(guard, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(guard, "logs.conf"), nil, 0o600); err != nil {
		t.Fatal(err)
	}
	if got := kind(); got != "template" {
		t.Errorf("a config from before the format is taken for %s", got)
	}
	conf := save()
	if !strings.Contains(conf, with) || strings.Contains(conf, plain) {
		t.Fatalf("the config does not name the format:\n%s", conf)
	}
	if err := os.Remove(filepath.Join(guard, "logs.conf")); err != nil {
		t.Fatal(err)
	}
	if got := kind(); got != "template" {
		t.Errorf("a config with the format is taken for %s", got)
	}
}

func TestPolicyKnowsTheFormatOfTheLogOfASite(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	conf := func(args string) error {
		return sites.CheckConf(o.App, "toko", strings.Replace(o.Base(), "root ", "access_log "+args+"; root ", 1))
	}
	own := o.App.LogDir + "/toko.log"
	for _, args := range []string{own, own + " macpanel_site", "off"} {
		if err := conf(args); err != nil {
			t.Errorf("access_log %s: %v", args, err)
		}
	}
	for _, args := range []string{own + " combined", own + " macpanel_site gzip", "off macpanel_site", "/etc/x macpanel_site", o.App.LogDir + "/lain.log macpanel_site"} {
		if conf(args) == nil {
			t.Errorf("access_log %s got through", args)
		}
	}
}
