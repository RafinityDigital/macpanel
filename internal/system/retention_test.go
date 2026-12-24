package system

import (
	"path/filepath"
	"strconv"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
)

func tmpStore(t *testing.T) *store.Store {
	t.Helper()
	st, err := store.OpenStore(filepath.Join(t.TempDir(), "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = st.DB.Close() })
	return st
}

func TestRetentionDaysDefaultsAndClamp(t *testing.T) {
	st := tmpStore(t)
	if a, j := retentionDays(st); a != auditKeepDays || j != jobsKeepDays {
		t.Fatalf("bawaan: %d %d", a, j)
	}
	cases := []struct {
		a, j         string
		wantA, wantJ int
	}{
		{"180", "30", 180, 30},
		{"90", "7", 90, 7},
		{"3650", "3650", 3650, 3650},
		{"89", "6", auditKeepDays, jobsKeepDays},
		{"3651", "3651", auditKeepDays, jobsKeepDays},
		{"0", "-5", auditKeepDays, jobsKeepDays},
		{"abc", "", auditKeepDays, jobsKeepDays},
		{"1e3", "9.5", auditKeepDays, jobsKeepDays},
		{" 120", "30 ", auditKeepDays, jobsKeepDays},
		{"99999999999999999999", "x", auditKeepDays, jobsKeepDays},
	}
	for _, c := range cases {
		st.SetSetting(keyAuditDays, c.a)
		st.SetSetting(keyJobsDays, c.j)
		if a, j := retentionDays(st); a != c.wantA || j != c.wantJ {
			t.Errorf("(%q,%q) -> %d,%d mau %d,%d", c.a, c.j, a, j, c.wantA, c.wantJ)
		}
	}
}

func TestPruneHistoryUsesConfiguredDaysAndKeepsMinimums(t *testing.T) {
	st := tmpStore(t)
	now := time.Unix(1_800_000_000, 0)
	day := 24 * time.Hour
	for i := 0; i < 1100; i++ { // 1100 audit berumur 200 hari
		st.Audit("a", "x", strconv.Itoa(i), "", now.Add(-200*day))
	}
	for i := 0; i < 300; i++ { // 300 job berumur 20 hari
		st.AddJob("a", "j", "ok", "", 0, now.Add(-20*day))
	}
	// bawaan (365/90): tidak ada yang cukup tua
	if a, j := pruneHistory(st, now); a != 0 || j != 0 {
		t.Fatalf("bawaan tidak boleh membuang apa pun: %d %d", a, j)
	}
	st.SetSetting(keyAuditDays, "180")
	st.SetSetting(keyJobsDays, "7")
	a, j := pruneHistory(st, now)
	if a != 100 { // 1100 lebih tua dari 180 hari, tapi sisa minimum 1000 baris
		t.Fatalf("audit dibuang=%d, mau 100 (sisa minimum %d)", a, auditKeepMin)
	}
	if j != 100 { // 300 lebih tua dari 7 hari, sisa minimum 200
		t.Fatalf("job dibuang=%d, mau 100 (sisa minimum %d)", j, jobsKeepMin)
	}
	if n, err := st.VerifyAudit(); err != nil || n != 1000 {
		t.Fatalf("rantai audit setelah dipangkas: n=%d err=%v", n, err)
	}
}

func TestHistStateMarksEditableAndFixedTables(t *testing.T) {
	st := tmpStore(t)
	st.SetSetting(keyAuditDays, "200")
	info := histState(st)
	by := map[string]histTable{}
	for _, tb := range info.Tables {
		by[tb.Table] = tb
	}
	if len(info.Tables) != 6 || info.MaxDays != MaxKeepDays || info.AuditDays != 200 || info.JobsDays != jobsKeepDays {
		t.Fatalf("info: %+v", info)
	}
	if a := by["audit"]; !a.Editable || a.KeepDays != 200 || a.MinDays != MinAuditDays || a.KeepMin != auditKeepMin {
		t.Fatalf("audit: %+v", a)
	}
	if j := by["jobs"]; !j.Editable || j.KeepDays != jobsKeepDays || j.MinDays != MinJobsDays || j.KeepMin != jobsKeepMin {
		t.Fatalf("jobs: %+v", j)
	}
	for _, id := range []string{"metrics", "netm", "netq", "hw"} {
		if m := by[id]; m.Editable || m.KeepDays != 7 {
			t.Errorf("%s harus tetap 7 hari dan tidak bisa diubah: %+v", id, m)
		}
	}
}
