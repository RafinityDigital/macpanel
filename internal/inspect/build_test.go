package inspect

import (
	"os"
	"strings"
	"testing"
)

// Without these tags the panel is 2 MB larger and the engine writes every upload to a file for a moment. Nothing else would tell that they got lost.
func TestThePanelIsBuiltWithTheTagsOfTheEngine(t *testing.T) {
	const tags = "no_fs_access,coraza.disabled_operators.validateSchema"
	for _, f := range []string{"scripts/build.sh", "Makefile", ".github/workflows/ci.yml"} {
		b, err := os.ReadFile("../../" + f)
		if err != nil {
			t.Fatal(err)
		}
		if !strings.Contains(string(b), "-tags="+tags) {
			t.Errorf("%s does not set -tags=%s", f, tags)
		}
	}
}
