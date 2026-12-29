package system

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

func TestBackupLocationFromConf(t *testing.T) {
	h := t.TempDir()
	if backupLocation(h) != "" {
		t.Fatal("without a file: should be the internal disk")
	}
	cases := []struct{ conf, want string }{
		{"BACKUP_DIR=/Volumes/SSD - Ext\n", "/Volumes/SSD - Ext"},
		{"OFFSITE_DIR=/Volumes/Lama\nBACKUP_DIR=/Volumes/Seagate/sub\n", "/Volumes/Seagate/sub"},
		{"BACKUP_DIR=\n", ""},
		{"BACKUP_DIR=/etc/passwd\n", ""},
		{"BACKUP_DIR=/Volumes/a/../../etc\n", ""},
		{"BACKUP_DIR=/Volumes/a/b/c/d/e\n", ""},
		{"OFFSITE_DIR=/Volumes/Lama\n", ""},
	}
	for _, c := range cases {
		writeCfg(t, h, "backup-dest.conf", c.conf)
		if got := backupLocation(h); got != c.want {
			t.Errorf("%q: got %q, want %q", c.conf, got, c.want)
		}
	}
}

func TestCatalogNewestOnlyCountsThatLocation(t *testing.T) {
	h := t.TempDir()
	if catalogNewest(h, "/Volumes/X") != nil {
		t.Fatal("without a catalog: should be nil")
	}
	writeCfg(t, h, "backup-catalog.json", `{"items":[
	 {"loc":"/Volumes/X","name":"20260101-020000","at":100,"skipped":["pgsql"]},
	 {"loc":"/Volumes/X","name":"20260105-020000","at":500,"skipped":["mariadb","mysql","aneh"],"purpose":"update"},
	 {"loc":"internal","name":"20260110-020000","at":900},
	 {"loc":"/Volumes/Y","name":"20260111-020000","at":950}]}`)
	b := catalogNewest(h, "/Volumes/X")
	if b == nil || b.Count != 2 || b.Name != "20260105-020000" || b.At != 500 || strings.Join(b.Skipped, ",") != "MySQL,MariaDB" || b.RegularAt != 100 {
		t.Fatalf("got %+v", b)
	}
	writeCfg(t, h, "backup-catalog.json", "{rusak")
	if catalogNewest(h, "/Volumes/X") != nil {
		t.Fatal("damaged catalog: should be nil, not a panic")
	}
}

// What was left out of the backup is read from the manifest of the NEWEST backup: after a complete backup, the warning is gone.
func TestBackupInfoReadsTheMissingDatabasesFromTheNewestManifest(t *testing.T) {
	h, root := t.TempDir(), t.TempDir()
	a, dir := newApp(t, h, root), filepath.Join(root, "backup/staging")
	for i, c := range []struct{ manifest, want string }{
		{"", ""}, // old backup: has no manifest
		{`{"manifest":1,"skipped":["mariadb","pgsql"]}`, "PostgreSQL,MariaDB"},
		{`{"manifest":1,"skipped":[]}`, ""},
		{`{"manifest":1,"skipped":"mariadb"}`, ""},
		{`{rusak`, ""},
	} {
		name := fmt.Sprintf("2026010%d-020000", i+1)
		mkBackup(t, dir, name)
		if c.manifest != "" {
			if err := os.WriteFile(filepath.Join(dir, name, "manifest.json"), []byte(c.manifest), 0o600); err != nil {
				t.Fatal(err)
			}
		}
		if b := backupInfo(a); b == nil || b.Name != name || strings.Join(b.Skipped, ",") != c.want {
			t.Errorf("%s: %+v, should be %q", c.manifest, b, c.want)
		}
	}
}

// A backup that was made for an update is the last backup, but the schedule goes by the last ordinary one. Backups from before the mark are ordinary.
func TestBackupInfoKnowsTheLastOrdinaryBackup(t *testing.T) {
	h, root := t.TempDir(), t.TempDir()
	a, dir := newApp(t, h, root), filepath.Join(root, "backup/staging")
	add := func(name, manifest string, at int64) {
		mkBackup(t, dir, name)
		if err := os.WriteFile(filepath.Join(dir, name, "manifest.json"), []byte(manifest), 0o600); err != nil {
			t.Fatal(err)
		}
		if err := os.Chtimes(filepath.Join(dir, name), time.Unix(at, 0), time.Unix(at, 0)); err != nil {
			t.Fatal(err)
		}
	}
	const update = `{"manifest":1,"skipped":[],"purpose":"update"}`
	add("20260102-020000", update, 200)
	if b := backupInfo(a); b.At != 200 || b.RegularAt != 0 || b.TurnAt() != 200 {
		t.Fatalf("only one for an update: it is all there is: %+v", b)
	}
	add("20260101-020000", `{"manifest":1,"skipped":[]}`, 100)
	add("20260103-020000", update, 300)
	b := backupInfo(a)
	if b.At != 300 || b.Name != "20260103-020000" || b.Count != 3 || b.RegularAt != 100 || b.TurnAt() != 100 {
		t.Fatalf("%+v", b)
	}
	writeCfg(t, h, "backup.conf", "ENABLED=0\n")
	if b := backupInfo(a); b.TurnAt() != 300 {
		t.Fatalf("without a schedule there is no turn, so any backup counts: %+v", b)
	}
}

func TestIsMountedDirRejectsMissingAndNonMountFolders(t *testing.T) {
	for _, p := range []string{"/Volumes/zz-tidak-ada", "/Volumes/zz-tidak-ada/sub", "/Volumes", "/tmp", "relatif"} {
		if isMountedDir(p) {
			t.Errorf("%q should not count as a mounted volume", p)
		}
	}
	if isMountedDir(t.TempDir()) {
		t.Error("an ordinary folder should not count as a volume")
	}
}

// A /Volumes entry that only points to the system volume (e.g. "Macintosh HD") is not a mounted disk: its device is the same as that of /Volumes.
func TestIsMountedDirIgnoresEntriesOnTheSystemVolume(t *testing.T) {
	ents, err := os.ReadDir("/Volumes")
	if err != nil {
		t.Skip("no /Volumes")
	}
	var root syscall.Stat_t
	if syscall.Stat("/Volumes", &root) != nil {
		t.Skip()
	}
	found := false
	for _, e := range ents {
		var st syscall.Stat_t
		if syscall.Stat("/Volumes/"+e.Name(), &st) == nil && st.Dev == root.Dev {
			found = true
			if isMountedDir("/Volumes/" + e.Name()) {
				t.Errorf("/Volumes/%s is on the system volume and should not count as a mounted disk", e.Name())
			}
		}
	}
	if !found {
		t.Skip("this machine has no /Volumes entry on the system volume")
	}
}

func newApp(t *testing.T, h, root string) *core.App {
	t.Helper()
	return &core.App{Home: h, Root: root, Now: func() time.Time { return time.Unix(2_000_000_000, 0) }}
}

func mkBackup(t *testing.T, dir, name string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Join(dir, name), 0o700); err != nil {
		t.Fatal(err)
	}
}

func TestBackupInfoInternalAndMissingExternalDisk(t *testing.T) {
	h, root := t.TempDir(), t.TempDir()
	a := newApp(t, h, root)
	if backupInfo(a) != nil {
		t.Fatal("without a backup: should be nil")
	}
	mkBackup(t, filepath.Join(root, "backup/staging"), "20260101-020000")
	mkBackup(t, filepath.Join(root, "backup/staging"), "20260102-020000")
	mkBackup(t, filepath.Join(root, "backup/staging"), "bukan-backup")
	b := backupInfo(a)
	if b == nil || b.Count != 2 || b.Name != "20260102-020000" || !b.Local || b.Loc != "" || b.LocMissing {
		t.Fatalf("internal: %+v", b)
	}
	// external location that is not mounted: what the catalog remembers, not "no backups yet"
	writeCfg(t, h, "backup-dest.conf", "BACKUP_DIR=/Volumes/zz-tidak-ada\n")
	if backupInfo(a) != nil {
		t.Fatal("disk unplugged and nothing in the catalog for that location: should be nil")
	}
	writeCfg(t, h, "backup-catalog.json", `{"items":[{"loc":"/Volumes/zz-tidak-ada","name":"20260105-020000","at":777},{"loc":"internal","name":"20260102-020000","at":5}]}`)
	b = backupInfo(a)
	if b == nil || !b.LocMissing || b.Loc != "zz-tidak-ada" || b.At != 777 || b.Count != 1 || b.Name != "20260105-020000" || b.Local {
		t.Fatalf("disk unplugged: %+v", b)
	}
}
