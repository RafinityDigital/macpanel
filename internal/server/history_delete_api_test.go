package server_test

import (
	"encoding/json"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func jobStatuses(t *testing.T, st *store.Store) map[string]int {
	t.Helper()
	rows, err := st.DB.Query("SELECT status FROM jobs")
	if err != nil {
		t.Fatal(err)
	}
	defer rows.Close()
	m := map[string]int{}
	for rows.Next() {
		var s string
		_ = rows.Scan(&s)
		m[s]++
	}
	return m
}

func TestJobDeleteOneNeedsAdminStepupAndNeverRunning(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	st := o.App.Store
	now := time.Now()
	bad := st.AddJob("a", "update_apply npm:9router", "gagal", "", 1, now)
	run := st.AddJob("a", "masih-berjalan", "berjalan", "", 0, now)
	path := "/api/jobs/" + strconv.FormatInt(bad, 10) + "/delete"
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", path, `{}`); code != 403 {
		t.Fatalf("tanpa step-up harus 403, dapat %d", code)
	}
	if st.GetJob(bad) == nil {
		t.Fatal("tanpa step-up job terhapus")
	}
	o.Stepup()
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/jobs/"+strconv.FormatInt(run, 10)+"/delete", `{}`); code != 409 {
		t.Fatalf("job berjalan harus ditolak 409, dapat %d", code)
	}
	for _, p := range []string{"/api/jobs/0/delete", "/api/jobs/-1/delete", "/api/jobs/x/delete"} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", p, `{}`); code != 400 {
			t.Errorf("%s harus 400, dapat %d", p, code)
		}
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/jobs/999999/delete", `{}`); code != 404 {
		t.Fatalf("job tidak ada harus 404, dapat %d", code)
	}
	if code, body := o.As(o.Cookie, o.Csrf, "POST", path, `{}`); code != 200 {
		t.Fatalf("hapus satu: %d %s", code, body)
	}
	if st.GetJob(bad) != nil || st.GetJob(run) == nil {
		t.Fatal("yang terhapus harus tepat job yang dipilih")
	}
	au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(au, "job_delete") || !strings.Contains(au, "update_apply npm:9router (gagal)") {
		t.Fatalf("penghapusan harus tercatat: %.400s", au)
	}
}

func TestJobDeleteManyFailedOrDone(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	st := o.App.Store
	now := time.Now()
	for _, s := range []string{"ok", "ok", "gagal", "timeout", "terputus", "berjalan", "antre"} {
		st.AddJob("a", "x", s, "", 0, now)
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/jobs/delete", `{"scope":"failed"}`); code != 403 {
		t.Fatalf("tanpa step-up harus 403, dapat %d", code)
	}
	o.Stepup()
	for _, b := range []string{`{}`, `{"scope":"all"}`, `{"scope":"FAILED"}`, `{"scope":""}`, `{"scope":1}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/jobs/delete", b); code != 400 {
			t.Errorf("harus 400: %s -> %d", b, code)
		}
	}
	code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/jobs/delete", `{"scope":"failed"}`)
	if code != 200 || !strings.Contains(body, `"deleted":3`) {
		t.Fatalf("hapus gagal: %d %s", code, body)
	}
	if m := jobStatuses(t, st); m["gagal"]+m["timeout"]+m["terputus"] != 0 || m["ok"] != 2 || m["berjalan"] != 1 || m["antre"] != 1 {
		t.Fatalf("sisa salah setelah hapus gagal: %v", m)
	}
	code, body = o.As(o.Cookie, o.Csrf, "POST", "/api/jobs/delete", `{"scope":"done"}`)
	if code != 200 || !strings.Contains(body, `"deleted":2`) {
		t.Fatalf("hapus selesai: %d %s", code, body)
	}
	if m := jobStatuses(t, st); len(m) != 2 || m["berjalan"] != 1 || m["antre"] != 1 {
		t.Fatalf("job antre/berjalan tidak boleh terhapus: %v", m)
	}
}

func TestAuditPruneBeforeKeepsChainValidAndLogsItself(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	st := o.App.Store
	old := o.Now().Add(-40 * 24 * time.Hour)
	for i := 0; i < 5; i++ {
		st.Audit("a", "lama", "x", "127.0.0.1", old)
	}
	recent := o.Now().Add(-time.Hour)
	st.Audit("a", "baru", "y", "127.0.0.1", recent)
	cut := strconv.FormatInt(o.Now().Add(-30*24*time.Hour).Unix(), 10)
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/audit/prune", `{"before":`+cut+`}`); code != 403 {
		t.Fatalf("tanpa step-up harus 403, dapat %d", code)
	}
	o.Stepup()
	future := strconv.FormatInt(o.Now().Add(time.Hour).Unix(), 10)
	for _, b := range []string{`{}`, `{"before":0}`, `{"before":-5}`, `{"before":` + future + `}`, `{"before":"1"}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/audit/prune", b); code != 400 {
			t.Errorf("harus 400: %s -> %d", b, code)
		}
	}
	code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/audit/prune", `{"before":`+cut+`}`)
	if code != 200 {
		t.Fatalf("prune: %d %s", code, body)
	}
	var v struct {
		Deleted int64 `json:"deleted"`
	}
	_ = json.Unmarshal([]byte(body), &v)
	if v.Deleted < 5 { // termasuk baris login/step-up penyiapan tes yang tercatat lebih dulu (pemangkasan selalu awalan rantai)
		t.Fatalf("harus membuang 5 baris lama: %s", body)
	}
	if _, err := st.VerifyAudit(); err != nil {
		t.Fatalf("rantai hash harus tetap valid: %v", err)
	}
	au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String()
	if strings.Contains(au, `"action":"lama"`) || !strings.Contains(au, `"action":"baru"`) || !strings.Contains(au, "audit_prune") {
		t.Fatalf("yang lama hilang, yang baru dan catatan pemangkasan tetap: %.600s", au)
	}
}

func TestHistoryDeleteViewerBlocked(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	id := o.App.Store.AddJob("a", "x", "gagal", "", 1, time.Now())
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	for p, b := range map[string]string{"/api/jobs/" + strconv.FormatInt(id, 10) + "/delete": `{}`, "/api/jobs/delete": `{"scope":"done"}`, "/api/audit/prune": `{"before":1}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", p, b); code != 403 {
			t.Errorf("viewer %s harus 403, dapat %d", p, code)
		}
	}
	if o.App.Store.GetJob(id) == nil {
		t.Fatal("viewer menghapus job")
	}
}
