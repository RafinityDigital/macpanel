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
	// the last backup is very old (recorded in the catalog), but the cause is an unplugged disk: the alert must be about the location, not "old backup"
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
			t.Fatal("must not also raise the 'old backup' alert")
		}
	}
}

func TestNoLocationAlertWhenTheLocationIsPresent(t *testing.T) {
	for _, a := range backupAlerts(&system.BackupInfo{At: 2_000_000_000 - 3600, Count: 3, Loc: "SSD - Ext"}) {
		if a.Code == "backup.loc" || a.Code == "backup.old" {
			t.Fatalf("the location exists and the backup is recent: %+v", a)
		}
	}
}

// A backup without one of the databases is still a recent backup, so no other alert mentions it: this one must name the engine.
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
		t.Error("an unplugged disk does not make that backup complete")
	}
	if a := find(&system.BackupInfo{At: fresh, Count: 4}); a != nil {
		t.Errorf("a complete backup: %+v", a)
	}
	// The backup disk is slow to answer: the last alert is kept, not "recovered".
	u := &unread{}
	unreadSystem(&system.SystemInfo{BackupUnknown: true}, u)
	if got := u.keep(nil, []Alert{{ID: "backup-partial"}}); len(got) != 1 {
		t.Errorf("gone while the backup info has not been read yet: %+v", got)
	}
}
