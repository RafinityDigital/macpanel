package server_test

import (
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestPolicyAllowDenyAuth(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	o.Stepup()
	if c, b := o.Settings("demo", o.GoodModel("php")); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	orig := o.SiteConf("demo")
	loc := "location ~ /\\.(?!well-known) { return 404; }"
	if !strings.Contains(orig, loc) {
		t.Fatal("the base pattern was not found")
	}
	try := func(repl string) int {
		c, _ := o.Post("/api/sites/demo/config", `{"sha":"`+crypto.Sha256hex(o.SiteConf("demo"))+`","content":`+testenv.JsonQuote(strings.Replace(orig, loc, repl, 1))+`}`)
		return c
	}
	for _, evil := range []string{
		"location /x { allow 100.64.0.1; return 404; }",            // no deny all: opens access beyond the tailnet
		"location /x { allow 100.64.0.1; deny 1.2.3.4; }",          // does not end with 'deny all'
		"location /x { allow all; deny all; }",                     // allow all
		"location /x { allow 0.0.0.0/0; deny all; }",               // public range
		"location /x { deny all; allow 100.64.0.1; }",              // order: allow comes last
		"location /x { auth_basic_user_file /etc/passwd; }",        // another file
		"location /x { auth_basic \"$x\"; }",                       // a variable
		"location /x { satisfy any; allow 100.64.0.1; deny all; }", // satisfy is not allowed
		"allow 100.64.0.1;",                                        // server level without deny all
	} {
		if c := try(evil); c != 400 {
			t.Errorf("should be rejected (%d): %s", c, evil)
		}
	}
	if c := try("location /x { allow 100.64.0.1; deny all; return 404; }"); c != 200 {
		t.Errorf("allow tailnet + deny all should be accepted: %d", c)
	}
}

func TestRawEditCannotHijackDomains(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	o.Stepup()
	os.WriteFile(filepath.Join(o.Home, "sites", "lain.conf"), []byte("server {\n    server_name lain.lab;\n}"), 0o644)
	if c, b := o.Settings("demo", o.GoodModel("php")); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	orig := o.SiteConf("demo")
	for _, host := range []string{"home.lab", "panel.lab", "kuma.lab", "lain.lab", "demo.lab"} {
		edit := strings.Replace(orig, "server_name demo.lab;", "server_name demo.lab "+host+";", 2)
		if c, _ := o.Post("/api/sites/demo/config", `{"sha":"`+crypto.Sha256hex(o.SiteConf("demo"))+`","content":`+testenv.JsonQuote(edit)+`}`); c != 400 {
			t.Errorf("the alias %s through the raw editor should be rejected: %d", host, c)
		}
	}
	edit := strings.Replace(orig, "server_name demo.lab;", "server_name demo.lab bebas.lab;", 2)
	if c, b := o.Post("/api/sites/demo/config", `{"sha":"`+crypto.Sha256hex(o.SiteConf("demo"))+`","content":`+testenv.JsonQuote(edit)+`}`); c != 200 {
		t.Errorf("a free alias should be accepted: %d %s", c, b)
	}
}

func TestSecretEncryptedAtRest(t *testing.T) {
	e := testenv.NewEnv(t)
	raw, _ := os.ReadFile(e.Dbp)
	if bytes.Contains(raw, []byte(crypto.B32.EncodeToString(e.Secret))) || bytes.Contains(raw, e.Secret) {
		t.Fatal("the TOTP secret is stored in plain text")
	}
	if _, err := crypto.Open(bytes.Repeat([]byte{9}, 32), testenv.MustUserEnc(e)); err == nil {
		t.Fatal("a wrong key can open the secret")
	}
}
