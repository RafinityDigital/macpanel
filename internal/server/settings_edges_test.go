package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// A full disk or a panel.db that cannot be written: "ok" for a change that was not saved leaves a lost phone trusted.
func TestAChangeThatWasNotSavedIsNotReportedAsSaved(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	st, uid := o.App.Store, o.App.Store.GetUser("admin").ID
	st.AddTrusted(uid, "ponsel hilang", o.Now())
	if _, err := st.DB.Exec("PRAGMA query_only=1"); err != nil {
		t.Fatal(err)
	}
	for _, c := range [][2]string{
		{"/api/settings", `{"name":"Kantor","theme":"dark"}`},
		{"/api/me/devices/revoke", `{"all":true}`},
		{"/api/me/sessions/revoke-others", `{}`},
		{"/api/history/retention", `{"audit_days":90,"jobs_days":30}`},
		{"/api/hw/thresholds", `{"reset":true}`},
		{"/api/hw/thresholds", `{}`},
		{"/api/exposure/allow", `{"entry":"mailpit:8026"}`},
		{"/api/notify", `{"min":"bad"}`},
	} {
		if code, b := o.Post(c[0], c[1]); code != 500 {
			t.Errorf("%s %s: %d %s", c[0], c[1], code, b)
		}
	}
	if n := len(st.ListTrusted(uid, "", o.Now())); n != 1 {
		t.Fatalf("the test setup is wrong, the device should still be there: %d", n)
	}
}

// One rejected value means that nothing is saved: a 400 response with a name that has silently changed (and no audit row) is misleading.
func TestSettingsAreSavedTogetherOrNotAtAll(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	if c, b := o.Post("/api/settings", `{"name":"Kantor","theme":"dark"}`); c != 200 {
		t.Fatalf("setup: %d %s", c, b)
	}
	for _, body := range []string{`{"name":"Lain","theme":"ungu"}`, `{"name":"<b>","theme":"light"}`, `{"name":"","theme":"light"}`, `{}`} {
		if c, b := o.Post("/api/settings", body); c != 400 {
			t.Fatalf("%s: %d %s", body, c, b)
		}
		if _, b := o.GetJSON("/api/settings"); !strings.Contains(b, `"name":"Kantor"`) || !strings.Contains(b, `"theme":"dark"`) {
			t.Fatalf("after %s was rejected: %s", body, b)
		}
	}
	for _, body := range []string{`{"name":"  Rumah  "}`, `{"theme":"system"}`} {
		if c, b := o.Post("/api/settings", body); c != 200 {
			t.Fatalf("%s: %d %s", body, c, b)
		}
	}
	if _, b := o.GetJSON("/api/settings"); !strings.Contains(b, `"name":"Rumah"`) || !strings.Contains(b, `"theme":"system"`) {
		t.Fatalf("saved one by one: %s", b)
	}
}
