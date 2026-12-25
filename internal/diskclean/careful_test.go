package diskclean

import (
	"os"
	"regexp"
	"testing"
)

// Every entry of the Careful tier in the Python catalog that has a fixed id must be recognized by careful(); otherwise the panel does not send
// --confirm-careful and its delete button is silently "skipped".
func TestCarefulStaticMatchesCatalog(t *testing.T) {
	b, err := os.ReadFile("../../cli/labcli/clean.py")
	if err != nil {
		t.Fatal(err)
	}
	re := regexp.MustCompile(`(?s)E\(\s*"([a-z0-9-]+)",\s*"[^"]*",\s*"careful"`)
	found := map[string]bool{}
	for _, m := range re.FindAllStringSubmatch(string(b), -1) {
		found[m[1]] = true
	}
	if len(found) == 0 {
		t.Fatal("no careful entry with a fixed name was read; the pattern in this test needs an update")
	}
	for id := range found {
		if len(careful([]string{id})) != 1 {
			t.Errorf("the careful entry %q in the catalog is not recognized by careful() in Go", id)
		}
	}
	for id := range carefulStatic {
		if !found[id] {
			t.Errorf("carefulStatic contains %q, which is not careful in the catalog", id)
		}
	}
}
