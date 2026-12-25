package server_test

import (
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Time limit reached: lab gets the chance to undo its own work; what refuses to stop (and its child processes) is killed all the same.
func TestTimeoutLetsLabCleanUpButNeverHangs(t *testing.T) {
	old := core.StopGrace
	t.Cleanup(func() { core.StopGrace = old })
	o := testenv.NewOpsEnv(t, `case "$1" in
rapi) trap 'touch "$HOME/bersih"; exit 143' TERM; sleep 60 & wait;;
bandel) trap '' TERM; sleep 60 & echo "$$ $!" > "$HOME/pid"; sleep 60;;
esac`)
	core.StopGrace = 20 * time.Second
	r := o.App.RunLabTimeout([]string{"rapi"}, "", 3*time.Second)
	if _, err := os.Stat(filepath.Join(o.Home, "bersih")); err != nil || !r.TimedOut {
		t.Fatalf("the undo had no chance to run: %+v", r)
	}
	core.StopGrace = time.Second
	if r := o.App.RunLabTimeout([]string{"bandel"}, "", 3*time.Second); !r.TimedOut {
		t.Fatalf("%+v", r)
	}
	b, err := os.ReadFile(filepath.Join(o.Home, "pid"))
	if err != nil {
		t.Fatal(err)
	}
	for _, s := range strings.Fields(string(b)) {
		pid, _ := strconv.Atoi(s)
		for end := time.Now().Add(10 * time.Second); syscall.Kill(pid, 0) == nil; time.Sleep(50 * time.Millisecond) {
			if time.Now().After(end) {
				t.Fatalf("process %d, which ignores SIGTERM, is still running", pid)
			}
		}
	}
}
