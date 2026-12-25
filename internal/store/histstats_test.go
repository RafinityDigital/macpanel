package store

import (
	"testing"
	"time"
)

func TestHistoryStatsCountsOldestAndEmptyTables(t *testing.T) {
	st := newTestStore(t)
	by := func() map[string]HistoryStat {
		m := map[string]HistoryStat{}
		for _, s := range st.HistoryStats() {
			m[s.Table] = s
		}
		return m
	}
	m := by()
	for _, tb := range []string{"audit", "jobs", "metrics", "netm", "netq", "hw"} {
		if s, ok := m[tb]; !ok || s.Rows != 0 || s.Oldest != 0 {
			t.Fatalf("empty %s should be 0/0, got %+v found=%v", tb, s, ok)
		}
	}
	seedAudit(st, 3, time.Unix(1_700_000_000, 0))
	st.AddJob("a", "x", "ok", "", 0, time.Unix(1_600_000_000, 0))
	st.AddJob("a", "y", "ok", "", 0, time.Unix(1_650_000_000, 0))
	m = by()
	if m["audit"].Rows != 3 || m["audit"].Oldest != 1_700_000_000 {
		t.Fatalf("audit: %+v", m["audit"])
	}
	if m["jobs"].Rows != 2 || m["jobs"].Oldest != 1_600_000_000 {
		t.Fatalf("jobs: %+v", m["jobs"])
	}
}

func TestDiskBytesReportsFileSize(t *testing.T) {
	st := newTestStore(t)
	seedAudit(st, 50, time.Unix(1_700_000_000, 0))
	db, wal := st.DiskBytes()
	if db+wal <= 0 {
		t.Fatalf("the sizes should be readable: db=%d wal=%d", db, wal)
	}
	_ = st.DB.Close()
	if d, w := st.DiskBytes(); d != 0 || w != 0 {
		t.Fatalf("a closed database should give 0/0 (no guessing), got %d/%d", d, w)
	}
}
