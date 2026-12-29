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
	if got == nil || got.Level != "warn" || got.Code != "backup.late" || got.Args["disk"] != "SSD - Ext" || !strings.Contains(got.Title, "SSD - Ext") || got.Link != "#/backup" {
		t.Fatalf("%+v", got)
	}
	for _, a := range as {
		if a.Code == "backup.old" {
			t.Fatal("must not also raise the 'old backup' alert")
		}
	}
}

// Between two backups the disk may be anywhere. Shortly before the next one it is reported, and a backup that is late is a NEW alert (another ID): the read mark
// of the first one must not hide it.
func TestAnUnpluggedBackupDiskIsReportedWhenABackupIsNear(t *testing.T) {
	const hour, day = int64(3600), int64(86400)
	for _, c := range []struct {
		name     string
		auto     bool
		every    int
		age      int64
		id, code string
	}{
		{"weekly, just unplugged", true, 7, hour, "", ""},
		{"weekly, more than a day to go", true, 7, 6*day - 1, "", ""},
		{"weekly, one day to go", true, 7, 6 * day, "backup-disk", "backup.loc"},
		{"weekly, still within its margin", true, 7, 7*day + 12*hour, "backup-disk", "backup.loc"},
		{"weekly, late", true, 7, 7*day + 12*hour + 1, "backup", "backup.late"},
		{"daily, just unplugged", true, 1, hour, "backup-disk", "backup.loc"},
		{"daily, late", true, 1, 36*hour + 1, "backup", "backup.late"},
		{"by hand, late", false, 7, 36*hour + 1, "backup", "backup.late"},
	} {
		var got []string
		for _, a := range backupAlerts(&system.BackupInfo{At: 2_000_000_000 - c.age, Count: 3, LocMissing: true, Loc: "SSD - Ext", Auto: c.auto, EveryDays: c.every}) {
			got = append(got, a.ID+" "+a.Code)
			if a.Code == "backup.late" && a.Args["n"] != c.age/day {
				t.Errorf("%s: %v days", c.name, a.Args["n"])
			}
		}
		if want := strings.TrimSpace(c.id + " " + c.code); strings.Join(got, ",") != want {
			t.Errorf("%s: %q, expected %q", c.name, got, want)
		}
	}
	u := &unread{}
	unreadSystem(&system.SystemInfo{BackupUnknown: true}, u)
	if got := u.keep(nil, []Alert{{ID: "backup-disk"}}); len(got) != 1 {
		t.Errorf("gone while the backup info has not been read yet: %+v", got)
	}
}

func TestUnpluggingTheBackupDiskRaisesOneAlertNotTwo(t *testing.T) {
	now := time.Unix(2_000_000_000, 0)
	seen := []SeenVolume{{Mount: "/Volumes/SSD - Ext", Name: "SSD - Ext", LastT: now.Unix() - 60}, {Mount: "/Volumes/SSD", Name: "SSD", LastT: now.Unix() - 60}}
	ids := func(loc string, age int64) string {
		si := &system.SystemInfo{DiskTotal: 100, DiskFree: 90, Mem: 10, Volumes: []system.Volume{{Mount: system.DataMount, Name: "utama", Total: 100, Used: 10}},
			Backup: &system.BackupInfo{At: now.Unix() - age, Count: 3, LocMissing: true, Loc: loc, Auto: true, EveryDays: 7}}
		var out []string
		for _, a := range ComputeAlerts(si, nil, nil, now, true, WithRecentVolumes(seen)) {
			out = append(out, a.ID)
		}
		return strings.Join(out, ",")
	}
	for _, c := range []struct{ name, loc, want string }{
		{"the disk itself", "SSD - Ext", "vol-gone-/Volumes/SSD,backup-disk"},
		{"a folder on it", "SSD - Ext/Mac/backup", "vol-gone-/Volumes/SSD,backup-disk"},
	} {
		if got := ids(c.loc, 7*86400); got != c.want {
			t.Errorf("%s: %s, expected %s", c.name, got, c.want)
		}
	}
	if got := ids("SSD - Ext", 3600); got != "vol-gone-/Volumes/SSD - Ext,vol-gone-/Volumes/SSD" {
		t.Errorf("no backup is near, so the disk is reported like any other: %s", got)
	}
}

// Backups for an update are deleted soon and do not take the turn of the schedule. They must not hide that the schedule stopped, and not raise a false alert.
func TestABackupForAnUpdateDoesNotStandInForTheSchedule(t *testing.T) {
	const now, hour, day = int64(2_000_000_000), int64(3600), int64(86400)
	for _, c := range []struct {
		name             string
		auto, missing    bool
		every            int
		last, regular, n int64
		code             string
	}{
		{"both recent", true, false, 1, hour, 20 * hour, 0, ""},
		{"daily schedule stopped", true, false, 1, hour, 40 * hour, 40, "backup.sched"},
		{"weekly, not due yet", true, false, 7, hour, 6 * day, 0, ""},
		{"weekly schedule stopped", true, false, 7, hour, 8 * day, 192, "backup.sched"},
		{"both old: the last backup is old", true, false, 1, 38 * hour, 90 * hour, 38, "backup.old"},
		{"only one for an update so far", true, false, 1, hour, 0, 0, ""},
		{"no schedule: any backup will do", false, false, 1, hour, 90 * hour, 0, ""},
		{"disk away, the next turn is near", true, true, 7, hour, 6 * day, 0, "backup.loc"},
		{"disk away, no turn is near", true, true, 7, hour, 2 * day, 0, ""},
		{"disk away, late", true, true, 7, 2 * day, 9 * day, 2, "backup.late"},
	} {
		b := &system.BackupInfo{At: now - c.last, Count: 5, Auto: c.auto, EveryDays: c.every, LocMissing: c.missing, Loc: "SSD - Ext"}
		if c.regular > 0 {
			b.RegularAt = now - c.regular
		}
		got, n := "", int64(0)
		for _, a := range backupAlerts(b) {
			got += a.Code
			if v, ok := a.Args["n"].(int64); ok {
				n = v
			}
		}
		if got != c.code || n != c.n {
			t.Errorf("%s: %q %d, expected %q %d", c.name, got, n, c.code, c.n)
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
