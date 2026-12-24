package server_test

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/updates"
)

var badPkgNames = []string{"", "x;id", "../x", "-rf", "--force", "A", "$(id)", strings.Repeat("a", 61), "a b", "tap/x/y", "x\x00", "é"}

func TestValidPackage(t *testing.T) {
	for _, bad := range badPkgNames {
		if updates.ValidPackage(bad) == "" {
			t.Errorf("%q harus ditolak", bad)
		}
	}
	for _, ok := range []string{"bat", "php@8.3", "visual-studio-code", "openssl@3", "c++filt"} {
		if msg := updates.ValidPackage(ok); msg != "" {
			t.Errorf("%q harus sah: %s", ok, msg)
		}
	}
}

func TestPackageRemovePreviewFilteredAndValidated(t *testing.T) {
	o := testenv.NewP3Env(t)
	before := o.Calls()
	for _, bad := range badPkgNames {
		if c, _ := o.Post("/api/packages/remove/preview", `{"name":`+pkgQ(bad)+`}`); c != 400 {
			t.Errorf("%q harus 400 -> %d", bad, c)
		}
	}
	if o.Calls() != before {
		t.Fatal("lab terpanggil oleh nama buruk")
	}
	c, b := o.Post("/api/packages/remove/preview", `{"name":"bat"}`)
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	for _, want := range []string{`"name":"bat"`, `"cask":false`, `"eligible":true`, `"size_kb":6472`, `"orphans":[{"name":"oniguruma","size_kb":10}]`, `"brewfile":["brew \"bat\""]`, `"command":"brew uninstall --formula bat"`, `"used_by":["fd"]`} {
		if !strings.Contains(b, want) {
			t.Errorf("pratinjau tanpa %s: %s", want, b)
		}
	}
	for _, bad := range []string{"evil", "x;rm", "rm -rf", "--force", "--zap", "; id", `\u001b`, "libx"} {
		if strings.Contains(b, bad) {
			t.Errorf("nilai asing %q lolos: %s", bad, b)
		}
	}
	if !strings.Contains(o.Calls(), "CALL:[pkg][remove][bat][--dry-run][--json]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	if c, b := o.Post("/api/packages/remove/preview", `{"name":"bruno","cask":true}`); c != 200 || !strings.Contains(b, `"command":"brew uninstall --cask bruno"`) {
		t.Fatalf("%d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[pkg][remove][bruno][--cask][--dry-run][--json]") {
		t.Fatalf("argv cask: %s", o.Calls())
	}
	if c, b := o.Post("/api/packages/remove/preview", `{"name":"zz-refused"}`); c != 422 || !strings.Contains(b, "boom") {
		t.Fatalf("penolakan lab harus 422 dengan pesannya: %d %s", c, b)
	}
}

func TestPackageRemoveNeedsConfirmAndStepUp(t *testing.T) {
	o := testenv.NewP3Env(t)
	if c, _ := o.Post("/api/packages/remove", `{"name":"bat","confirm":"bat"}`); c != 403 {
		t.Fatalf("tanpa step-up harus 403: %d", c)
	}
	if strings.Contains(o.Calls(), "[pkg][remove]") {
		t.Fatal("lab terpanggil tanpa step-up")
	}
	o.Stepup()
	for _, body := range []string{`{"name":"bat","confirm":"ba"}`, `{"name":"bat"}`, `{"name":"bat","confirm":"BAT"}`} {
		if c, _ := o.Post("/api/packages/remove", body); c != 400 {
			t.Errorf("%s harus 400: %d", body, c)
		}
	}
	for _, bad := range badPkgNames {
		if c, _ := o.Post("/api/packages/remove", `{"name":`+pkgQ(bad)+`,"confirm":`+pkgQ(bad)+`}`); c != 400 {
			t.Errorf("%q harus 400: %d", bad, c)
		}
	}
	if strings.Contains(o.Calls(), "[pkg][remove]") {
		t.Fatalf("masukan buruk sampai ke lab: %s", o.Calls())
	}
	// Cache inventaris terisi, lalu harus dibuang setelah job selesai.
	o.GetJSON("/api/updates/inventory")
	n := strings.Count(o.Calls(), "[update][inventory]")
	c, b := o.Post("/api/packages/remove", `{"name":"bruno","cask":true,"confirm":"bruno"}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	if j := o.WaitJob(testenv.JobID(t, b)); j.Status != "ok" {
		t.Fatalf("%+v", j)
	}
	calls := o.Calls()
	if !strings.Contains(calls, "CALL:[pkg][remove][bruno][--cask][--yes]") {
		t.Fatalf("argv: %s", calls)
	}
	for _, bad := range []string{"--force", "--zap", "--dry-run][--yes"} {
		if strings.Contains(calls, bad) {
			t.Fatalf("argv tidak boleh memuat %s: %s", bad, calls)
		}
	}
	o.GetJSON("/api/updates/inventory")
	if strings.Count(o.Calls(), "[update][inventory]") != n+1 {
		t.Fatal("cache inventaris harus dibuang setelah hapus paket")
	}
	au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(au, "pkg_remove") || !strings.Contains(au, "bruno (cask)") {
		t.Fatalf("audit harus mencatat aksi dan nama paket: %.400s", au)
	}
}

func TestPackageAutoremovePreviewAndRun(t *testing.T) {
	o := testenv.NewP3Env(t)
	c, b := o.Post("/api/packages/autoremove/preview", `{}`)
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	for _, want := range []string{`"name":"oniguruma"`, `"blocked":["libyaml","zz"]`, `"total_kb":16`, `"expect":"abcdef012345"`, `"affected":["bat"]`} {
		if !strings.Contains(b, want) {
			t.Errorf("pratinjau tanpa %s: %s", want, b)
		}
	}
	for _, bad := range []string{"a;b", "$(id)", "hacker", "999999"} {
		if strings.Contains(b, bad) {
			t.Errorf("nilai asing %q lolos: %s", bad, b)
		}
	}
	if c, _ := o.Post("/api/packages/autoremove", `{"confirm":"autoremove","expect":"abcdef012345"}`); c != 403 {
		t.Fatalf("tanpa step-up harus 403: %d", c)
	}
	o.Stepup()
	for _, body := range []string{`{"confirm":"autoremove"}`, `{"confirm":"autoremove","expect":"ABCDEF012345"}`, `{"confirm":"autoremove","expect":"abc; id"}`, `{"confirm":"--yes","expect":"abcdef012345"}`, `{"confirm":"","expect":"abcdef012345"}`} {
		if c, _ := o.Post("/api/packages/autoremove", body); c != 400 {
			t.Errorf("%s harus 400: %d", body, c)
		}
	}
	if strings.Contains(o.Calls(), "[pkg][autoremove][--yes]") {
		t.Fatal("masukan buruk sampai ke lab")
	}
	c, b = o.Post("/api/packages/autoremove", `{"confirm":"autoremove","expect":"abcdef012345"}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[pkg][autoremove][--yes][--expect][abcdef012345]") {
		t.Fatalf("argv: %s", o.Calls())
	}
}

func TestPackageRoutesViewerRejected(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.Stepup()
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	for p, body := range map[string]string{
		"/api/packages/remove/preview":     `{"name":"bat"}`,
		"/api/packages/remove":             `{"name":"bat","confirm":"bat"}`,
		"/api/packages/autoremove/preview": `{}`,
		"/api/packages/autoremove":         `{"confirm":"autoremove","expect":"abcdef012345"}`,
	} {
		if c, _ := o.As(o.Cookie, o.Csrf, "POST", p, body); c != 403 {
			t.Errorf("viewer %s -> %d, harus 403", p, c)
		}
	}
	if strings.Contains(o.Calls(), "[pkg]") {
		t.Fatalf("viewer memicu lab: %s", o.Calls())
	}
}

func TestInventoryActionColumnsSanitized(t *testing.T) {
	o := testenv.NewP3Env(t)
	c, b := o.GetJSON("/api/updates/inventory")
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	var body struct{ Items []updates.InvRow }
	if err := json.Unmarshal([]byte(b), &body); err != nil {
		t.Fatal(err)
	}
	by := map[string]updates.InvRow{}
	for _, r := range body.Items {
		by[r.Name] = r
	}
	if !by["bat"].Removable || !by["bruno"].Removable {
		t.Errorf("alat dan cask yang layak harus boleh dihapus: %+v %+v", by["bat"], by["bruno"])
	}
	if by["git"].Removable || by["git"].Block != "protected" || by["git"].ProtectedReason != "deploy" {
		t.Errorf("paket terlindungi tidak boleh dihapus: %+v", by["git"])
	}
	if by["jq"].Removable || by["jq"].Block != "protected" {
		t.Errorf("kode block asing harus jadi terkunci: %+v", by["jq"])
	}
	if by["nginx"].Removable || by["nginx"].AppID != "nginx" {
		t.Errorf("layanan: %+v", by["nginx"])
	}
	if by["gost"].Removable || by["gost"].AppID != "" {
		t.Errorf("layanan tidak pernah dihapus dari Terpasang dan app_id asing dibuang: %+v", by["gost"])
	}
	if by["protobuf"].Removable {
		t.Errorf("pustaka tidak pernah dihapus per paket: %+v", by["protobuf"])
	}
	if !strings.Contains(b, `"autoremove":["oniguruma","someone/tap/libx"]`) {
		t.Errorf("daftar autoremove: %s", b)
	}
}

func TestParseInventoryNeverMarksProtectedRemovable(t *testing.T) {
	rows, err := updates.ParseInventory(`{"items":[{"name":"mise","version":"1","kind":"tool","removable":true,"protected_reason":"runtime"},{"name":"zlib","version":"1","kind":"lib","removable":true},{"name":"x","version":"1","kind":"runtime","removable":true},{"name":"c","version":"1","kind":"app","cask":true,"removable":true,"protected_reason":"weird"}]}`)
	if err != nil || len(rows) != 4 {
		t.Fatalf("%+v %v", rows, err)
	}
	for _, r := range rows {
		if r.Removable {
			t.Errorf("%s tidak boleh removable: %+v", r.Name, r)
		}
	}
	if rows[3].ProtectedReason != "code" || rows[3].Block != "protected" {
		t.Errorf("alasan asing: %+v", rows[3])
	}
}

func pkgQ(s string) string {
	b, _ := json.Marshal(s)
	return string(b)
}
