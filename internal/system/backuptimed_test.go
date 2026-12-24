package system

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// Disk lokasi backup yang macet tidak boleh menahan ringkasan sistem: batas tunggu habis -> unknown, bukan "belum ada backup".
func TestBackupInfoTimedDoesNotBlock(t *testing.T) {
	a := &core.App{Home: t.TempDir(), Root: t.TempDir()}
	h := core.Local[bkHolder](a, "backup-info")
	h.running = true // pembacaan sebelumnya masih tertahan disk
	start := time.Now()
	v, unknown := backupInfoTimed(a, 50*time.Millisecond)
	if time.Since(start) > 40*time.Millisecond {
		t.Fatalf("tidak boleh menunggu saat pembacaan lain masih berjalan")
	}
	if v != nil || !unknown {
		t.Fatalf("belum pernah terbaca: harus unknown, dapat %v %v", v, unknown)
	}
	h.mu.Lock()
	h.last, h.has, h.running = &BackupInfo{At: 7}, true, true
	h.mu.Unlock()
	v, unknown = backupInfoTimed(a, 50*time.Millisecond)
	if v == nil || v.At != 7 || unknown {
		t.Fatalf("harus memakai hasil terakhir yang diketahui, dapat %v %v", v, unknown)
	}
}

func TestBackupInfoTimedReadsNormally(t *testing.T) {
	a := &core.App{Home: t.TempDir(), Root: t.TempDir()}
	v, unknown := backupInfoTimed(a, 2*time.Second)
	if unknown {
		t.Fatalf("folder lokal cepat terbaca, tidak boleh unknown")
	}
	_ = v // tanpa backup: nil
}
