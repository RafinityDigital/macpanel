package server_test

import (
	"os"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Ganti versi database dan pemindahan data Docker sah berjalan lebih lama dari LongTimeout. Lewat batas itu prosesnya di-SIGKILL, jadi pemulihan
// otomatisnya tidak sempat jalan: database tertinggal beku atau mati, Docker tertinggal mati.
func TestCutoverJobsOutliveTheOrdinaryLimit(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if err := os.WriteFile(o.App.LabBin, []byte("#!/bin/sh\nsleep 1\necho SELESAI\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	o.App.LongTimeout = 200 * time.Millisecond
	o.Stepup()
	for _, c := range [][2]string{
		{"/api/db/pgsql/upgrade", `{"version":"18","mode":"switch","confirm":"postgresql@18"}`},
		{"/api/docker/location/move", `{"target":"internal"}`},
	} {
		if code, b := o.Post(c[0], c[1]); code != 202 {
			t.Fatalf("%s: %d %s", c[0], code, b)
		}
	}
	o.App.BG.Wait()
	if _, b := o.GetJSON("/api/jobs"); strings.Contains(b, "timeout") || strings.Count(b, `"ok"`) < 2 {
		t.Fatalf("job dipotong batas biasa: %s", b)
	}
}
