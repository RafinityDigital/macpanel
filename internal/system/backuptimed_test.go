package system

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// A stuck disk at the backup location must not hold up the system summary: timeout -> unknown, not "no backups yet".
func TestBackupInfoTimedDoesNotBlock(t *testing.T) {
	a := &core.App{Home: t.TempDir(), Root: t.TempDir()}
	h := core.Local[bkHolder](a, "backup-info")
	h.running = true // the previous read is still held up by the disk
	start := time.Now()
	v, unknown := backupInfoTimed(a, time.Minute)
	if time.Since(start) > 30*time.Second { // far from the minute, and far from what a busy machine needs for nothing
		t.Fatalf("must not wait while another read is still running")
	}
	if v != nil || !unknown {
		t.Fatalf("never read yet: should be unknown, got %v %v", v, unknown)
	}
	h.mu.Lock()
	h.last, h.has, h.running = &BackupInfo{At: 7}, true, true
	h.mu.Unlock()
	v, unknown = backupInfoTimed(a, 50*time.Millisecond)
	if v == nil || v.At != 7 || unknown {
		t.Fatalf("should use the last known result, got %v %v", v, unknown)
	}
}

func TestBackupInfoTimedReadsNormally(t *testing.T) {
	a := &core.App{Home: t.TempDir(), Root: t.TempDir()}
	v, unknown := backupInfoTimed(a, 2*time.Second)
	if unknown {
		t.Fatalf("a local folder reads fast, it must not be unknown")
	}
	_ = v // without a backup: nil
}
