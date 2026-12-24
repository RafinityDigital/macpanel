package overview

import (
	"strings"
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

// Backup tanpa salah satu database tetap backup yang baru, jadi tidak ada peringatan lain yang menyebutnya: yang ini harus menyebut nama mesinnya.
func TestPartialBackupNamesTheMissingDatabasesUntilACompleteOne(t *testing.T) {
	find := func(b *system.BackupInfo) *Alert {
		for _, a := range backupAlerts(b) {
			if a.ID == "backup-partial" {
				return &a
			}
		}
		return nil
	}
	fresh := int64(2_000_000_000 - 3600)
	a := find(&system.BackupInfo{At: fresh, Count: 3, Skipped: []string{"MySQL", "MariaDB"}})
	if a == nil || a.Level != "warn" || a.Code != "backup.partial" || a.Args["names"] != "MySQL, MariaDB" || !strings.Contains(a.Detail, "MySQL, MariaDB") || a.Link != "#/backup" {
		t.Fatalf("%+v", a)
	}
	if a := find(&system.BackupInfo{At: 1_000, Count: 3, LocMissing: true, Loc: "SSD - Ext", Skipped: []string{"MySQL"}}); a == nil {
		t.Error("disk dicabut tidak membuat backup itu lengkap")
	}
	if a := find(&system.BackupInfo{At: fresh, Count: 4}); a != nil {
		t.Errorf("backup lengkap: %+v", a)
	}
	// Disk backup sedang lambat menjawab: peringatan terakhir dipertahankan, bukan "pulih".
	u := &unread{}
	unreadSystem(&system.SystemInfo{BackupUnknown: true}, u)
	if got := u.keep(nil, []Alert{{ID: "backup-partial"}}); len(got) != 1 {
		t.Errorf("hilang saat info backup belum terbaca: %+v", got)
	}
}
