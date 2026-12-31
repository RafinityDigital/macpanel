package archtest

import (
	"go/parser"
	"go/token"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"testing"
)

const mod = "github.com/RafinityDigital/macpanel/"

// Dependency rules (see docs/architecture): a lower layer must not import a higher one, and domain packages do not import each other. This test fails when a
// rule is broken.
var layer = map[string]int{
	"internal/crypto":  0,
	"internal/inspect": 0, // reads the input of strangers in a process of its own, so it must not reach anything else of the panel
	"internal/qr":      0,
	"internal/version": 0,
	"internal/store":   1,
	"internal/core":    2,
	// domain: layer 3 (everything that is not listed here)
	"internal/overview": 4, // aggregator: may read several domains
	"internal/menubar":  4, // the same, for the menu bar app
	"internal/server":   5, // composition root: wires all domains together
	"cmd/panel":         6,
	"cmd/genapi":        6, // generates the API specification from the route table
	"cmd/fwhelper":      6, // root helper for the firewall (a separate process, not part of the panel)
	"internal/testenv":  6, // test utilities
}

func layerOf(dir string) int {
	if l, ok := layer[dir]; ok {
		return l
	}
	return 3
}

func imports(t *testing.T, dir string) map[string]bool {
	t.Helper()
	fset := token.NewFileSet()
	entries, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	out := map[string]bool{}
	for _, e := range entries {
		if e.IsDir() || !strings.HasSuffix(e.Name(), ".go") || strings.HasSuffix(e.Name(), "_test.go") {
			continue
		}
		f, err := parser.ParseFile(fset, filepath.Join(dir, e.Name()), nil, parser.ImportsOnly)
		if err != nil {
			t.Fatal(err)
		}
		for _, im := range f.Imports {
			if path := strings.Trim(im.Path.Value, `"`); strings.HasPrefix(path, mod) {
				out[strings.TrimPrefix(path, mod)] = true
			}
		}
	}
	return out
}

func TestDependencyRules(t *testing.T) {
	root := filepath.Join("..", "..")
	var dirs []string
	for _, base := range []string{"internal", "cmd"} {
		filepath.WalkDir(filepath.Join(root, base), func(p string, d os.DirEntry, err error) error {
			if err == nil && d.IsDir() {
				if m, _ := filepath.Glob(filepath.Join(p, "*.go")); len(m) > 0 {
					rel, _ := filepath.Rel(root, p)
					dirs = append(dirs, filepath.ToSlash(rel))
				}
			}
			return nil
		})
	}
	sort.Strings(dirs)
	if len(dirs) < 10 {
		t.Fatalf("too few packages found (%d); wrong path?", len(dirs))
	}
	for _, dir := range dirs {
		if dir == "internal/archtest" || dir == "internal/testenv" {
			continue
		}
		from := layerOf(dir)
		for imp := range imports(t, filepath.Join(root, dir)) {
			to := layerOf(imp)
			switch {
			case to > from:
				t.Errorf("%s (layer %d) imports %s (layer %d): the dependency direction is reversed", dir, from, imp, to)
			case from == 3 && to == 3:
				t.Errorf("%s imports %s: domain packages must not import each other (move what they share to internal/core)", dir, imp)
			case from == to && dir != imp && from != 4:
				t.Errorf("%s imports %s on the same layer", dir, imp)
			}
		}
	}
}

func TestSQLOnlyInStore(t *testing.T) {
	// internal/store is the only place that may import database/sql and the SQLite driver
	root := filepath.Join("..", "..")
	fset := token.NewFileSet()
	filepath.WalkDir(filepath.Join(root, "internal"), func(p string, d os.DirEntry, err error) error {
		if err != nil || d.IsDir() || !strings.HasSuffix(p, ".go") || strings.HasSuffix(p, "_test.go") {
			return nil
		}
		rel, _ := filepath.Rel(root, p)
		if strings.HasPrefix(filepath.ToSlash(rel), "internal/store/") {
			return nil
		}
		f, err := parser.ParseFile(fset, p, nil, parser.ImportsOnly)
		if err != nil {
			t.Error(err)
			return nil
		}
		for _, im := range f.Imports {
			if path := strings.Trim(im.Path.Value, `"`); path == "database/sql" || strings.HasPrefix(path, "modernc.org/sqlite") {
				t.Errorf("%s imports %s: SQL is allowed only in internal/store", rel, path)
			}
		}
		return nil
	})
}
