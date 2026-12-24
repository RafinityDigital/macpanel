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
			t.Errorf("demo.%s harus alias lokal", tld)
		}
		if publicHostOK(a, "demo."+tld) || hasPublicAlias(a, []string{"demo." + tld}) {
			t.Errorf("demo.%s tidak boleh dianggap publik", tld)
		}
		other := map[string]string{"lab": "test", "test": "lab", "home.arpa": "lab", "internal": "lab"}[tld]
		if aliasOK(a, "demo."+other) {
			t.Errorf("demo.%s bukan alias lokal ketika akhiran %s", other, tld)
		}
		if !publicHostOK(a, "demo.example.com") || !hasPublicAlias(a, []string{"demo.example.com"}) {
			t.Errorf("host umum harus dikenali sebagai publik (%s)", tld)
		}
		if got := localAliases(a, []string{"a." + tld, "b.example.com", "c." + other}); len(got) != 1 || got[0] != "a."+tld {
			t.Errorf("localAliases(%s) = %v", tld, got)
		}
	}
}

func TestOldSuffixIsNotPublicDuringMigration(t *testing.T) {
	a := tldApp(t, "test", "lab")
	if publicHostOK(a, "x.lab") {
		t.Error("selama migrasi nama .lab (akhiran lama) bukan nama publik")
	}
	if publicHostOK(a, "x.test") {
		t.Error("akhiran baru bukan nama publik")
	}
	b := tldApp(t, "test", "")
	if !publicHostOK(b, "x.lab") {
		t.Error("tanpa migrasi, .lab hanyalah nama biasa")
	}
	for _, bad := range []string{"x.local", "x.localhost", "justone", "1.2.3.4", "a.b.", "UP.example.com", "-x.example.com"} {
		if publicHostOK(b, bad) {
			t.Errorf("%q tidak boleh diterima sebagai host umum", bad)
		}
	}
}
