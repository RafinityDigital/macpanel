package main

import (
	"path/filepath"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// Setara terminal untuk pengaturan di halaman Keamanan: panel yang sedang berjalan membaca nilai yang sama.
func TestSettingsSetSessionIdle(t *testing.T) {
	st, err := store.OpenStore(filepath.Join(t.TempDir(), "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	if !cliAdmin(st, "settings", "set", []string{"session-idle", "60"}, cliOpts{}) {
		t.Fatal("perintah tidak dikenal")
	}
	if st.IdleTTL() != time.Hour {
		t.Fatalf("batas %s", st.IdleTTL())
	}
	if r := st.RecentAudit(1); len(r) != 1 || r[0].Action != "session_idle" || r[0].Detail != "30 -> 60 menit" || r[0].User != "cli" {
		t.Fatalf("audit: %+v", r)
	}
}
