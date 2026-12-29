package server_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/system"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// One stuck disk makes `macpanel sys volumes` fail all the time. The old list stays visible, but it is not a new measurement, and that must not happen silently.
func TestADiskListThatCannotBeReadIsNotANewMeasurementAndIsReported(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$1 $2" in
"sys volumes") [ -f "$(dirname "$0")/macet" ] && exit 1; printf '{"volumes":[{"name":"M","mount":"/System/Volumes/Data","total":10,"used":1},{"name":"U","mount":"/Volumes/U","kind":"external","total":10,"used":1}]}';;
"service list") printf '[]';;
*) echo ok;; esac`)
	stuck := filepath.Join(o.Home, "macet")
	lastSeen := func() int64 {
		s := o.App.Store.VolSeriesAll(0, 60)
		if len(s) != 1 {
			t.Fatalf("disk history: %+v", s)
		}
		return s[0].LastT
	}
	alerts := func() string { _, b := o.GetJSON("/api/alerts"); return b }

	system.SampleVolumes(o.App, o.Now())
	first := lastSeen()
	if err := os.WriteFile(stuck, nil, 0o600); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 3; i++ {
		o.Advance(3 * time.Minute)
		system.SampleVolumes(o.App, o.Now())
	}
	if got := lastSeen(); got != first {
		t.Fatalf("the old list was recorded as a new measurement: %d, should be %d", got, first)
	}
	if b := alerts(); strings.Contains(b, "Daftar disk") {
		t.Fatalf("a short failure does not need an alert yet: %s", b)
	}
	o.Advance(10 * time.Minute)
	if b := alerts(); !strings.Contains(b, `"id":"disks-unread"`) || strings.Contains(b, `"id":"vol-gone-`) {
		t.Fatalf("after 19 minutes of failures: %s", b)
	}
	if err := os.Remove(stuck); err != nil {
		t.Fatal(err)
	}
	o.Advance(2 * time.Minute)
	if b := alerts(); strings.Contains(b, "disks-unread") {
		t.Fatalf("readable again: %s", b)
	}
}
