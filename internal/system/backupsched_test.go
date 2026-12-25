package system

import (
	"os"
	"path/filepath"
	"testing"
)

func writeCfg(t *testing.T, home, name, body string) {
	t.Helper()
	d := filepath.Join(home, ".config/macminiops")
	if err := os.MkdirAll(d, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(d, name), []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestBackupScheduleReadsConf(t *testing.T) {
	h := t.TempDir()
	if a, e := backupSchedule(h); !a || e != 1 {
		t.Fatalf("without a file: should be on and daily, got %v %d", a, e)
	}
	writeCfg(t, h, "backup.conf", "KEEP=4\nENABLED=1\nEVERY_DAYS=7\n")
	if a, e := backupSchedule(h); !a || e != 7 {
		t.Fatalf("weekly and on: %v %d", a, e)
	}
	writeCfg(t, h, "backup.conf", "ENABLED=0\nEVERY_DAYS=7\n")
	if a, _ := backupSchedule(h); a {
		t.Fatal("ENABLED=0 should be off")
	}
	writeCfg(t, h, "backup.conf", "EVERY_DAYS=99\n")
	if _, e := backupSchedule(h); e != 1 {
		t.Fatalf("outside 1-30 should be ignored, got %d", e)
	}
}

func TestOffsiteInfoStates(t *testing.T) {
	h := t.TempDir()
	if o := offsiteInfo(h, 1000); o.Configured {
		t.Fatal("without a destination: should not be configured")
	}
	// DIR must start with /Volumes; use a real path below /Volumes for the "configured" code path without a disk
	writeCfg(t, h, "backup-dest.conf", "OFFSITE_DIR=/Volumes/zz-tidak-ada/mm\n")
	o := offsiteInfo(h, 1000)
	if !o.Configured || o.OK || o.Error != "belum pernah tersalin" {
		t.Fatalf("never copied yet: %+v", o)
	}
	writeCfg(t, h, "offsite-last.json", `{"ok":false,"dir":"/Volumes/zz-tidak-ada/mm","at":900,"error":"disk /Volumes/zz-tidak-ada tidak terpasang"}`)
	if o := offsiteInfo(h, 1000); o.OK || o.Error != "disk /Volumes/zz-tidak-ada tidak terpasang" {
		t.Fatalf("a failure should carry the reason that the script recorded: %+v", o)
	}
	writeCfg(t, h, "offsite-last.json", `{"ok":true,"name":"20261204-020000","dir":"/Volumes/disk-lain/mm","at":900}`)
	if o := offsiteInfo(h, 1000); o.OK || o.Error != "belum pernah tersalin" {
		t.Fatalf("a record for another destination should be ignored: %+v", o)
	}
	writeCfg(t, h, "offsite-last.json", `{"ok":true,"name":"20261204-020000","dir":"/Volumes/zz-tidak-ada/mm","at":900}`)
	if o := offsiteInfo(h, 1000); o.OK {
		t.Fatalf("the copy is not on the disk: must not be ok: %+v", o)
	}
	if o := offsiteInfo(h, 900+15*86400); o.OK || o.Error != "salinan terakhir lebih dari 14 hari lalu" {
		t.Fatalf("stale: %+v", o)
	}
}
