package server_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/updates"
)

func TestParseCheckFiltersNewFields(t *testing.T) {
	c, err := updates.ParseCheck(`{"items":[
{"kind":"lib","source":"homebrew","name":"protobuf","from":"36.2","to":"37.0","target":"protobuf","note":"bulk","used_by":["mysql@8.4","a b","netdata"],"pinned_dependents":["mysql@8.4"],"blocked_by":["mysql@8.4","$(id)"],"skip":"blocked","homepage":"https://protobuf.dev/"},
{"kind":"tool","source":"homebrew","name":"ripgrep","from":"15.2.0","to":"16.0.0","major":true,"upgradable":true,"target":"ripgrep","note":"major","homepage":"javascript:alert(1)","action_page":"../x","skip":"hapus"}]}`)
	if err != nil || len(c.Items) != 2 {
		t.Fatalf("%+v %v", c, err)
	}
	p, r := c.Items[0], c.Items[1]
	if strings.Join(p.UsedBy, ",") != "mysql@8.4,netdata" || strings.Join(p.BlockedBy, ",") != "mysql@8.4" || p.Skip != "blocked" || p.Homepage != "https://protobuf.dev/" {
		t.Fatalf("protobuf: %+v", p)
	}
	if r.Homepage != "" || r.ActionPage != "" || r.Skip != "blocked" {
		t.Fatalf("nilai asing harus dibuang/diamankan: %+v", r)
	}
}

func TestUpdatesPlanEndpoint(t *testing.T) {
	o := testenv.NewP3Env(t)
	before := o.Calls()
	for _, tg := range []string{"", "x;y", "-rf", "panel", "npm:../x", "mise:ruby", "newver:php:8.1", "../x"} {
		if c, _ := o.GetJSON("/api/updates/plan?target=" + tg); c != 400 {
			t.Errorf("target %q harus 400 -> %d", tg, c)
		}
	}
	if o.Calls() != before {
		t.Fatal("lab terpanggil oleh target buruk")
	}
	c, b := o.GetJSON("/api/updates/plan?target=lib:all")
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	for _, want := range []string{`"target":"lib:all"`, `"name":"netdata"`, `"pinned":[{"name":"mysql@8.4"`, `"restart":["mysql@8.4","netdata"]`, `"reason":"major"`, `"notes":["pinned-skipped:mysql@8.4"]`} {
		if !strings.Contains(b, want) {
			t.Errorf("rencana tanpa %s: %s", want, b)
		}
	}
	for _, bad := range []string{"a;b", "$(id)", "evil", "<script>"} {
		if strings.Contains(b, bad) {
			t.Errorf("nilai asing %q lolos: %s", bad, b)
		}
	}
	if !strings.Contains(o.Calls(), "CALL:[update][plan][lib:all][--json]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	// Penolakan lab diteruskan sebagai pesan (mis. formula di-pin), bukan 502 umum.
	if c, b := o.GetJSON("/api/updates/plan?target=zz-refused"); c != 422 || !strings.Contains(b, "di-pin") {
		t.Fatalf("%d %s", c, b)
	}
}

func TestUpdatesInventoryEndpointCachedAndFiltered(t *testing.T) {
	o := testenv.NewP3Env(t)
	c, b := o.GetJSON("/api/updates/inventory")
	if c != 200 || !strings.Contains(b, `"name":"protobuf"`) || !strings.Contains(b, `"used_by":["mysql@8.4","netdata"]`) {
		t.Fatalf("%d %s", c, b)
	}
	for _, bad := range []string{"x;y", `"kind":"hacker"`, "javascript:", "bad name"} {
		if strings.Contains(b, bad) {
			t.Errorf("%q lolos: %s", bad, b)
		}
	}
	n := strings.Count(o.Calls(), "[update][inventory]")
	o.GetJSON("/api/updates/inventory")
	if strings.Count(o.Calls(), "[update][inventory]") != n {
		t.Fatal("inventaris harus dari cache dalam CheckTTL")
	}
	o.GetJSON("/api/updates/inventory?fresh=1")
	if strings.Count(o.Calls(), "[update][inventory]") != n+1 {
		t.Fatal("fresh=1 harus membaca ulang")
	}
}

func TestUpdateApplyPartialStatus(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.Stepup()
	c, b := o.Post("/api/updates/apply", `{"target":"zz-partial","confirm":"zz-partial"}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	if j := o.WaitJob(testenv.JobID(t, b)); j.Status != store.JobPartial {
		t.Fatalf("kode keluar 3 pada update_apply harus 'sebagian': %+v", j)
	}
	// Kode 3 pada aksi lain tetap gagal (arti 'sebagian' hanya untuk aksi yang mendukungnya).
	os.WriteFile(filepath.Join(o.Home, "exit3"), nil, 0o644)
	defer os.Remove(filepath.Join(o.Home, "exit3"))
	o.Now = o.Now.Add(store.StepupTTL + time.Second)
	o.Stepup()
	c, b = o.Post("/api/updates/pin", `{"name":"composer","pin":true}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	if j := o.WaitJob(testenv.JobID(t, b)); j.Status != "gagal" {
		t.Fatalf("aksi lain dengan kode 3 harus gagal: %+v", j)
	}
}
