package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Satu nilai yang ditolak berarti tidak ada yang tersimpan: jawaban 400 dengan nama yang diam-diam sudah berganti (dan tanpa baris audit) menyesatkan.
func TestSettingsAreSavedTogetherOrNotAtAll(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	if c, b := o.Post("/api/settings", `{"name":"Kantor","theme":"dark"}`); c != 200 {
		t.Fatalf("persiapan: %d %s", c, b)
	}
	for _, body := range []string{`{"name":"Lain","theme":"ungu"}`, `{"name":"<b>","theme":"light"}`, `{"name":"","theme":"light"}`, `{}`} {
		if c, b := o.Post("/api/settings", body); c != 400 {
			t.Fatalf("%s: %d %s", body, c, b)
		}
		if _, b := o.GetJSON("/api/settings"); !strings.Contains(b, `"name":"Kantor"`) || !strings.Contains(b, `"theme":"dark"`) {
			t.Fatalf("setelah %s ditolak: %s", body, b)
		}
	}
	for _, body := range []string{`{"name":"  Rumah  "}`, `{"theme":"system"}`} {
		if c, b := o.Post("/api/settings", body); c != 200 {
			t.Fatalf("%s: %d %s", body, c, b)
		}
	}
	if _, b := o.GetJSON("/api/settings"); !strings.Contains(b, `"name":"Rumah"`) || !strings.Contains(b, `"theme":"system"`) {
		t.Fatalf("simpan satu per satu: %s", b)
	}
}
