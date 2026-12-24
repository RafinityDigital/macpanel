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

// Satu disk yang macet membuat `lab sys volumes` gagal terus. Daftar lama tetap tampil, tetapi bukan pengukuran baru dan tidak boleh diam-diam.
func TestADiskListThatCannotBeReadIsNotANewMeasurementAndIsReported(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$1 $2" in
"sys volumes") [ -f "$(dirname "$0")/macet" ] && exit 1; printf '{"volumes":[{"name":"M","mount":"/System/Volumes/Data","total":10,"used":1},{"name":"U","mount":"/Volumes/U","kind":"external","total":10,"used":1}]}';;
"service list") printf '[]';;
*) echo ok;; esac`)
	stuck := filepath.Join(filepath.Dir(o.App.LabBin), "macet")
	lastSeen := func() int64 {
		s := o.App.Store.VolSeriesAll(0, 60)
		if len(s) != 1 {
			t.Fatalf("riwayat disk: %+v", s)
		}
		return s[0].LastT
	}
	alerts := func() string { _, b := o.GetJSON("/api/alerts"); return b }

	system.SampleVolumes(o.App, o.Now)
	first := lastSeen()
	if err := os.WriteFile(stuck, nil, 0o600); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 3; i++ {
		o.Now = o.Now.Add(3 * time.Minute)
		system.SampleVolumes(o.App, o.Now)
	}
	if got := lastSeen(); got != first {
		t.Fatalf("daftar lama dicatat sebagai pengukuran baru: %d, seharusnya %d", got, first)
	}
	if b := alerts(); strings.Contains(b, "Daftar disk") {
		t.Fatalf("gagal sebentar belum perlu diperingatkan: %s", b)
	}
	o.Now = o.Now.Add(10 * time.Minute)
	if b := alerts(); !strings.Contains(b, `"id":"disks-unread"`) || strings.Contains(b, `"id":"vol-gone-`) {
		t.Fatalf("setelah 19 menit gagal: %s", b)
	}
	if err := os.Remove(stuck); err != nil {
		t.Fatal(err)
	}
	o.Now = o.Now.Add(2 * time.Minute)
	if b := alerts(); strings.Contains(b, "disks-unread") {
		t.Fatalf("terbaca lagi: %s", b)
	}
}
