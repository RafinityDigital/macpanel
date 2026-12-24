package server_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/databases"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func slowLab(t *testing.T, path string) {
	t.Helper()
	if err := os.WriteFile(path, []byte("#!/bin/sh\nsleep 1\necho SELESAI\n"), 0o755); err != nil {
		t.Fatal(err)
	}
}

// Dump tumbuh bersama datanya, dan hapus database selalu membuat dump dulu. Dengan batas aksi cepat (2 menit) database besar tidak pernah bisa
// di-dump atau dihapus dari panel: prosesnya di-SIGKILL di tengah jalan dan hasilnya "timeout".
func TestDumpAndDropOutliveTheQuickActionLimit(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	slowLab(t, o.App.LabBin)
	o.Stepup()
	o.App.Timeout = 200 * time.Millisecond
	for _, c := range [][2]string{
		{"/api/db/mariadb/toko/dump", `{}`},
		{"/api/db/pgsql/toko/drop", `{"confirm":"toko"}`},
	} {
		if code, b := o.Post(c[0], c[1]); code != 200 || !strings.Contains(b, "SELESAI") {
			t.Errorf("%s dipotong batas aksi cepat: %d %s", c[0], code, b)
		}
	}
}

// Backup ke disk USB yang lambat, memindahkan sepuluh backup, dan memuat dump besar sah berjalan lebih dari 30 menit. Lewat batas itu prosesnya
// di-SIGKILL: backup dari panel tidak pernah selesai, dan database tertinggal separuh termuat.
func TestBackupAndRestoreJobsOutliveTheOrdinaryLimit(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	slowLab(t, o.App.LabBin)
	o.Stepup()
	o.App.LongTimeout = 200 * time.Millisecond
	dump := "toko-mariadb-20260101-020000.sql.gz"
	if err := os.MkdirAll(databases.DumpDir(o.App), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(databases.DumpDir(o.App), dump), []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	for _, c := range [][2]string{
		{"/api/backups/run", `{}`},
		{"/api/backups/move", `{"names":["20260101-020000"]}`},
		{"/api/restore/check", `{"loc":"internal","name":"20260101-020000"}`},
		{"/api/db/mariadb/toko/restore", `{"file":"` + dump + `"}`},
	} {
		if code, b := o.Post(c[0], c[1]); code != 202 {
			t.Fatalf("%s: %d %s", c[0], code, b)
		}
	}
	o.App.BG.Wait()
	if _, b := o.GetJSON("/api/jobs"); strings.Contains(b, "timeout") || strings.Count(b, `"ok"`) < 4 {
		t.Fatalf("job dipotong batas biasa: %s", b)
	}
}
