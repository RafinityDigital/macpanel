package server_test

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestHistoryStorageReadAndAuth(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/history/storage", "")
	if code != 200 {
		t.Fatalf("GET: %d %s", code, body)
	}
	var v struct {
		DBBytes   int64 `json:"db_bytes"`
		MaxDays   int   `json:"max_days"`
		AuditDays int   `json:"audit_days"`
		JobsDays  int   `json:"jobs_days"`
		Tables    []struct {
			ID       string `json:"id"`
			Editable bool   `json:"editable"`
			KeepDays int    `json:"keep_days"`
		} `json:"tables"`
	}
	if err := json.Unmarshal([]byte(body), &v); err != nil {
		t.Fatal(err)
	}
	if v.DBBytes <= 0 || v.MaxDays != 3650 || v.AuditDays != 365 || v.JobsDays != 90 || len(v.Tables) != 6 {
		t.Fatalf("content: %+v", v)
	}
	if code, _ := o.As("", "", "GET", "/api/history/storage", ""); code != 401 {
		t.Fatalf("anonymous GET should give 401, got %d", code)
	}
}

func TestSetRetentionValidationStepupAudit(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	good := `{"audit_days":200,"jobs_days":30}`
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/history/retention", good); code != 403 {
		t.Fatalf("should give 403 without step-up, got %d", code)
	}
	if o.App.Store.Setting("retention.audit_days", "") != "" {
		t.Fatal("must not change settings without step-up")
	}
	o.Stepup()
	bad := []string{
		`{}`, `{"audit_days":200}`, `{"jobs_days":30}`, `{"audit_days":89,"jobs_days":30}`, `{"audit_days":200,"jobs_days":6}`,
		`{"audit_days":3651,"jobs_days":30}`, `{"audit_days":200,"jobs_days":3651}`, `{"audit_days":0,"jobs_days":0}`, `{"audit_days":-1,"jobs_days":30}`,
		`{"audit_days":"200","jobs_days":30}`, `{"audit_days":200.5,"jobs_days":30}`, `{"audit_days":null,"jobs_days":30}`,
	}
	for _, b := range bad {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/history/retention", b); code != 400 {
			t.Errorf("should give 400: %s -> %d", b, code)
		}
	}
	if o.App.Store.Setting("retention.audit_days", "") != "" || o.App.Store.Setting("retention.jobs_days", "") != "" {
		t.Fatal("invalid input must not be stored")
	}
	for _, b := range []string{`{"audit_days":90,"jobs_days":7}`, `{"audit_days":3650,"jobs_days":3650}`} {
		if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/history/retention", b); code != 200 {
			t.Fatalf("valid limit %s: %d %s", b, code, body)
		}
	}
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/history/retention", good); code != 200 || !strings.Contains(body, `"audit_days":200`) {
		t.Fatalf("valid: %d %s", code, body)
	}
	if o.App.Store.Setting("retention.audit_days", "") != "200" || o.App.Store.Setting("retention.jobs_days", "") != "30" {
		t.Fatal("the settings were not saved")
	}
	au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(au, "retention_set") || !strings.Contains(au, "3650") {
		t.Fatalf("the audit should record the change: %.300s", au)
	}
}

func TestSetRetentionApplyNowPrunesAndNeverTouchesRunningJobs(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.Stepup()
	st := o.App.Store
	old := time.Now().Add(-60 * 24 * time.Hour)
	run := st.AddJob("a", "masih-berjalan", "berjalan", "", 0, old)
	for i := 0; i < 260; i++ {
		st.AddJob("a", "selesai", "ok", "", 0, old)
	}
	code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/history/retention", `{"audit_days":365,"jobs_days":30,"apply_now":false}`)
	if code != 200 || !strings.Contains(body, `"jobs":0`) {
		t.Fatalf("must not prune without apply_now: %d %s", code, body)
	}
	code, body = o.As(o.Cookie, o.Csrf, "POST", "/api/history/retention", `{"audit_days":365,"jobs_days":30,"apply_now":true}`)
	if code != 200 {
		t.Fatalf("apply_now: %d %s", code, body)
	}
	var v struct {
		Pruned map[string]int64 `json:"pruned"`
	}
	_ = json.Unmarshal([]byte(body), &v)
	if v.Pruned["jobs"] < 50 {
		t.Fatalf("old jobs should be pruned (at least 200 stay): %s", body)
	}
	if st.GetJob(run) == nil {
		t.Fatal("a job that is still running was deleted")
	}
}

func TestSetRetentionViewerAndAnonymousBlocked(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, _ := o.As("", "", "POST", "/api/history/retention", `{"audit_days":200,"jobs_days":30}`); code != 401 {
		t.Fatalf("anonymous should give 401, got %d", code)
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/history/retention", `{"audit_days":200,"jobs_days":30}`); code != 403 {
		t.Fatalf("viewer should give 403, got %d", code)
	}
	if o.App.Store.Setting("retention.audit_days", "") != "" {
		t.Fatal("a viewer changed the settings")
	}
}
