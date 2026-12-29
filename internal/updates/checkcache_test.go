package updates_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// The network drops for a moment while the page opens: the result "brew could not be read" must not last for half an hour.
func TestAPartlyFailedCheckIsRetriedSoon(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	t.Cleanup(o.App.BG.Wait)
	list := filepath.Join(o.Home, "list")
	put := func(s string) {
		if err := os.WriteFile(list, []byte(s), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	o.SetLab("cat " + list + "\n")
	put(`{"items":[],"pins":[],"errors":["homebrew"]}`)
	if _, b := o.GetJSON("/api/updates"); !strings.Contains(b, `"homebrew"`) {
		t.Fatalf("setup: %s", b)
	}
	put(`{"items":[],"pins":[],"errors":[]}`)
	if _, b := o.GetJSON("/api/updates"); !strings.Contains(b, `"homebrew"`) {
		t.Fatalf("within 2 minutes the result should be reused, without checking the network on every click: %s", b)
	}
	o.Advance(3 * time.Minute)
	if _, b := o.GetJSON("/api/updates"); !strings.Contains(b, `"checking":true`) {
		t.Fatalf("a new check should be on its way: %s", b)
	}
	o.App.BG.Wait()
	if _, b := o.GetJSON("/api/updates"); strings.Contains(b, `"homebrew"`) || !strings.Contains(b, `"checking":false`) {
		t.Fatalf("after the network is back: %s", b)
	}
	put(`{"items":[],"pins":[],"errors":["mise"]}`)
	o.Advance(20 * time.Minute)
	if _, b := o.GetJSON("/api/updates"); strings.Contains(b, `"mise"`) {
		t.Fatalf("a complete result should still be used for 30 minutes: %s", b)
	}
}
