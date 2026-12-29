package core

import (
	"os"
	"path/filepath"
	"testing"
)

func TestCLIOfTheFolder(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "server/scripts")
	bin, old := filepath.Join(dir, "macpanel"), filepath.Join(dir, "lab")
	if got := CLI(root); got != bin {
		t.Errorf("nothing is there: %s", got)
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(old, nil, 0o755); err != nil {
		t.Fatal(err)
	}
	if got := CLI(root); got != old {
		t.Errorf("new code next to the links of 1.9.x: %s", got)
	}
	if err := os.Symlink("lab", bin); err != nil {
		t.Fatal(err)
	}
	if got := CLI(root); got != bin {
		t.Errorf("both are there: %s", got)
	}
}

func TestCutName(t *testing.T) {
	for _, c := range []struct {
		out, why string
		ok       bool
	}{
		{"macpanel: situs tidak ada\n", "situs tidak ada", true},
		{"lab: situs tidak ada\n", "situs tidak ada", true}, // the history of before 1.10.0
		{"macpanel:tanpa spasi", "tanpa spasi", true},
		{"Traceback (most recent call last)", "Traceback (most recent call last)", false},
		{"collab: x", "collab: x", false},
		{"==> x\nlab: y", "==> x\nlab: y", false},
		{"", "", false},
	} {
		if why, ok := CutName(c.out); why != c.why || ok != c.ok {
			t.Errorf("CutName(%q) = %q, %v", c.out, why, ok)
		}
	}
}

func TestLastRefusal(t *testing.T) {
	for out, want := range map[string]string{
		"==> brew\nmacpanel: netdata tidak terpasang\n": "netdata tidak terpasang",
		"==> brew\nlab: netdata tidak terpasang\n":      "netdata tidak terpasang",
		"lab: satu\nmacpanel: dua\nlanjutan":            "dua\nlanjutan",
		"tanpa nama\nbaris lain\n":                      "tanpa nama\nbaris lain",
		"":                                              "",
	} {
		if got := LastRefusal(out); got != want {
			t.Errorf("LastRefusal(%q) = %q, want %q", out, got, want)
		}
	}
}
