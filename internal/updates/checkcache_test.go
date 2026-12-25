package updates_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/updates"
)

// An update check that has already read the old list and then finishes AFTER an update has completed must not store that old list: for 30 minutes the Updates
// page would offer a package that was just installed.
func TestCheckStartedBeforeAnUpdateIsNotCached(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	list, started, gate := filepath.Join(o.Home, "list"), filepath.Join(o.Home, "started"), filepath.Join(o.Home, "gate")
	row := `{"items":[{"kind":"tool","source":"homebrew","name":"jq","from":"1.0","to":"1.1","major":false,"target":"jq"}],"pins":[],"errors":[]}`
	if err := os.WriteFile(list, []byte(row), 0o600); err != nil {
		t.Fatal(err)
	}
	o.SetLab("out=$(cat " + list + ")\ntouch " + started + "\nwhile [ ! -e " + gate + " ]; do sleep 0.02; done\nprintf '%s' \"$out\"\n")
	slow := make(chan string)
	go func() { _, b := o.GetJSON("/api/updates"); slow <- b }()
	for i := 0; i < 200; i++ {
		if _, err := os.Stat(started); err == nil {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	// the update finishes: the list changes, the cache is dropped
	_ = os.WriteFile(list, []byte(`{"items":[],"pins":[],"errors":[]}`), 0o600)
	updates.ForgetCheck(o.App)
	_ = os.WriteFile(gate, nil, 0o600)
	if b := <-slow; !strings.Contains(b, `"jq"`) {
		t.Fatalf("wrong test setup, the old check should see the old list: %s", b)
	}
	if _, b := o.GetJSON("/api/updates"); strings.Contains(b, `"jq"`) {
		t.Fatalf("the old list was stored after the update finished: %s", b)
	}
}

// The network drops for a moment while the page opens: the result "brew could not be read" must not last for half an hour.
func TestAPartlyFailedCheckIsRetriedSoon(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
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
	if _, b := o.GetJSON("/api/updates"); strings.Contains(b, `"homebrew"`) {
		t.Fatalf("after the network is back: %s", b)
	}
	put(`{"items":[],"pins":[],"errors":["mise"]}`)
	o.Advance(20 * time.Minute)
	if _, b := o.GetJSON("/api/updates"); strings.Contains(b, `"mise"`) {
		t.Fatalf("a complete result should still be used for 30 minutes: %s", b)
	}
}
