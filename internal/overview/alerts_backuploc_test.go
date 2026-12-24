package overview

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/system"
)

func backupAlerts(b *system.BackupInfo) []Alert {
	si := &system.SystemInfo{DiskTotal: 100, DiskFree: 90, Mem: 10, Backup: b}
	return ComputeAlerts(si, nil, nil, time.Unix(2_000_000_000, 0), true)
}

func TestMissingBackupLocationWarnsWithTheDiskNameAndNotAsStale(t *testing.T) {
	// backup terakhir sudah sangat lama (tercatat di katalog), tetapi penyebabnya disk dicabut: peringatannya harus lokasi, bukan "backup lama"
	as := backupAlerts(&system.BackupInfo{At: 1_000, Count: 3, LocMissing: true, Loc: "SSD - Ext", Auto: true, EveryDays: 1})
	var got *Alert
	for i := range as {
		if as[i].ID == "backup" {
			got = &as[i]
		}
	}
	if got == nil || got.Level != "warn" || got.Code != "backup.loc" || got.Args["disk"] != "SSD - Ext" || got.Link != "#/backup" {
		t.Fatalf("%+v", got)
	}
	for _, a := range as {
		if a.Code == "backup.old" {
			t.Fatal("tidak boleh ikut memberi peringatan 'backup lama'")
		}
	}
}

func TestNoLocationAlertWhenTheLocationIsPresent(t *testing.T) {
	for _, a := range backupAlerts(&system.BackupInfo{At: 2_000_000_000 - 3600, Count: 3, Loc: "SSD - Ext"}) {
		if a.Code == "backup.loc" || a.Code == "backup.old" {
			t.Fatalf("lokasi ada dan backup baru: %+v", a)
		}
	}
}
