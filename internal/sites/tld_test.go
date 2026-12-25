package sites

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
)

func tldApp(t *testing.T, tld, old string) *core.App {
	root := t.TempDir()
	if err := os.MkdirAll(filepath.Join(root, "server"), 0o755); err != nil {
		t.Fatal(err)
	}
	w := func(n, v string) {
		if err := os.WriteFile(filepath.Join(root, "server", n), []byte(v+"\n"), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	w("tld", tld)
	if old != "" {
		w("tld-old", old)
	}
	return &core.App{TLD: tld, Root: root}
}

func TestAliasUsesConfiguredSuffixIncludingMultiLabel(t *testing.T) {
	for _, tld := range []string{"lab", "test", "home.arpa", "internal"} {
		a := tldApp(t, tld, "")
		if !aliasOK(a, "demo."+tld) || !aliasValid(a, "demo."+tld) {
			t.Errorf("demo.%s should be a local alias", tld)
		}
		if publicHostOK(a, "demo."+tld) || hasPublicAlias(a, []string{"demo." + tld}) {
			t.Errorf("demo.%s must not be treated as public", tld)
		}
		other := map[string]string{"lab": "test", "test": "lab", "home.arpa": "lab", "internal": "lab"}[tld]
		if aliasOK(a, "demo."+other) {
			t.Errorf("demo.%s should not be a local alias when the suffix is %s", other, tld)
		}
		if !publicHostOK(a, "demo.example.com") || !hasPublicAlias(a, []string{"demo.example.com"}) {
			t.Errorf("a public host name should be recognized as public (%s)", tld)
		}
		if got := localAliases(a, []string{"a." + tld, "b.example.com", "c." + other}); len(got) != 1 || got[0] != "a."+tld {
			t.Errorf("localAliases(%s) = %v", tld, got)
		}
	}
}

func TestOldSuffixIsNotPublicDuringMigration(t *testing.T) {
	a := tldApp(t, "test", "lab")
	if publicHostOK(a, "x.lab") {
		t.Error("during a migration a .lab name (the old suffix) should not be a public name")
	}
	if publicHostOK(a, "x.test") {
		t.Error("the new suffix should not be a public name")
	}
	b := tldApp(t, "test", "")
	if !publicHostOK(b, "x.lab") {
		t.Error("without a migration, .lab should be an ordinary name")
	}
	for _, bad := range []string{"x.local", "x.localhost", "justone", "1.2.3.4", "a.b.", "UP.example.com", "-x.example.com"} {
		if publicHostOK(b, bad) {
			t.Errorf("%q must not be accepted as a public host name", bad)
		}
	}
}
