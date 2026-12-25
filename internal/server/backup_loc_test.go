package server_test

import (
	"net/url"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestBackupListAndLocationsCarryLocationFields(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeDev)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/backups", "")
	if code != 200 || !strings.Contains(body, `"loc":"internal"`) || !strings.Contains(body, `"available":true`) || !strings.Contains(body, `"active":"internal"`) || !strings.Contains(body, `"path":"~/MacPanel/backup/staging/20261116-180701"`) {
		t.Fatalf("GET /api/backups (harus membawa path folder tiap backup): %d %s", code, body)
	}
	code, body = o.As(o.Cookie, o.Csrf, "GET", "/api/backups/locations", "")
	if code != 200 || !strings.Contains(body, `"locations"`) || !strings.Contains(body, `"weak_perms"`) || !strings.Contains(body, `"active":"internal"`) {
		t.Fatalf("GET /api/backups/locations: %d %s", code, body)
	}
}

// Daftar backup menyebut mesin yang tidak ikut; backup lengkap tidak membawa keterangannya.
func TestBackupListSaysWhichDatabasesAreMissing(t *testing.T) {
	o := testenv.NewOpsEnv(t, `printf '{"backups":[{"name":"20261116-180701","at":2,"size":1,"files":["a"],"loc":"internal","available":true,"path":"~/x","skipped":["mariadb"]},{"name":"20261115-180701","at":1,"size":1,"files":["a"],"loc":"internal","available":true,"path":"~/y","skipped":[]}],"active":"internal"}'`)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/backups", "")
	if code != 200 || strings.Count(body, `"skipped"`) != 1 || !strings.Contains(body, `"path":"~/x","skipped":["mariadb"]`) {
		t.Fatalf("GET /api/backups: %d %s", code, body)
	}
}

func TestBackupLocationSetValidatesAndNeedsStepUp(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeDev)
	for _, bad := range []string{`{"loc":""}`, `{"loc":"/tmp/x"}`, `{"loc":"/Volumes/../etc"}`, `{"loc":"/Volumes/a/../b"}`, `{"loc":"internal; rm -rf /"}`, `{"loc":"internal\n"}`, `{"loc":"/Volumes/a/b/c/d/e"}`, `{"loc":"/Volumes/"}`, `{}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/backups/location", bad); code != 400 {
			t.Errorf("%s harus 400, dapat %d", bad, code)
		}
	}
	if strings.Contains(o.Calls(), "[loc][set]") {
		t.Fatalf("masukan tidak valid tidak boleh sampai ke lab: %q", o.Calls())
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/backups/location", `{"loc":"/Volumes/SSD - Ext"}`); code == 200 {
		t.Fatal("tanpa step-up tidak boleh berhasil")
	}
	o.Stepup()
	for _, ok := range []string{`{"loc":"internal"}`, `{"loc":"/Volumes/SSD - Ext"}`, `{"loc":"/Volumes/Seagate/macpanel"}`} {
		if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/backups/location", ok); code != 200 {
			t.Fatalf("%s: %d %s", ok, code, body)
		}
	}
	c := o.Calls()
	for _, want := range []string{"[backup][loc][set][--loc][internal]", "[backup][loc][set][--loc][/Volumes/SSD - Ext]", "[--loc][/Volumes/Seagate/macpanel]"} {
		if !strings.Contains(c, want) {
			t.Errorf("hilang %s di %q", want, c)
		}
	}
}

func TestBackupMoveValidatesNamesAndRunsAsJob(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeDev)
	many := make([]string, 11)
	for i := range many {
		many[i] = `"20260101-0200` + string(rune('0'+i/10)) + string(rune('0'+i%10)) + `"`
	}
	for _, bad := range []string{`{"names":[]}`, `{}`, `{"names":["../../x"]}`, `{"names":["20260101-020000","20260101-020000"]}`, `{"names":["20260101-02000"]}`, `{"names":[` + strings.Join(many, ",") + `]}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/backups/move", bad); code != 400 {
			t.Errorf("%.60s harus 400, dapat %d", bad, code)
		}
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/backups/move", `{"names":["20260101-020000"]}`); code == 202 || code == 200 {
		t.Fatal("tanpa step-up tidak boleh memulai pemindahan")
	}
	if strings.Contains(o.Calls(), "[loc][move]") {
		t.Fatalf("tanpa step-up lab tidak boleh dipanggil: %q", o.Calls())
	}
	o.Stepup()
	code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/backups/move", `{"names":["20260101-020000","20260102-020000"]}`)
	if code != 202 {
		t.Fatalf("move: %d %s", code, body)
	}
	if !waitCall(t, o, "[backup][loc][move][--names][20260101-020000][20260102-020000]") {
		t.Fatalf("argumen salah: %q", o.Calls())
	}
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/backups/move", `{"names":["20260103-020000"],"locs":["/Volumes/SSD - Ext"]}`); code != 202 {
		t.Fatalf("move of one copy: %d %s", code, body)
	}
	if !waitCall(t, o, "[move][--names][20260103-020000][--from][/Volumes/SSD - Ext]") {
		t.Fatalf("the location of the copy is missing: %q", o.Calls())
	}
}

func TestBackupLocationForgetValidatesAndNeedsStepUp(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeDev)
	for _, bad := range []string{`{"loc":""}`, `{"loc":"internal"}`, `{"loc":"/tmp/x"}`, `{"loc":"/Volumes/../etc"}`, `{"loc":"/Volumes/a/b/c/d/e"}`, `{}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/backups/location/forget", bad); code != 400 {
			t.Errorf("%s harus 400, dapat %d", bad, code)
		}
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/backups/location/forget", `{"loc":"/Volumes/HDD - RA"}`); code == 200 {
		t.Fatal("tanpa step-up tidak boleh berhasil")
	}
	if strings.Contains(o.Calls(), "[loc][forget]") {
		t.Fatalf("tanpa step-up atau dengan masukan salah, lab tidak boleh dipanggil: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/backups/location/forget", `{"loc":"/Volumes/HDD - RA"}`); code != 200 {
		t.Fatalf("forget: %d %s", code, body)
	}
	if !strings.Contains(o.Calls(), "[backup][loc][forget][--loc][/Volumes/HDD - RA]") {
		t.Fatalf("argumen salah: %q", o.Calls())
	}
}

func TestBackupBrowsePathRulesAllowRealNamesAndKeepShellSafety(t *testing.T) {
	o := testenv.NewDB8Env(t)
	for _, p := range []string{"MacPanel/wwwroot/app/(main)", "app/[id]/page.tsx", "docs/100%/a b.txt", "caf\u00e9/\u65e5\u672c.txt", "a/._b"} {
		if w := o.Do("GET", "/api/backups/ls?name=20261117-023004&part=developer&prefix="+url.QueryEscape(p), "", o.Cookie, "", nil); w.Code != 200 {
			t.Errorf("nama nyata %q harus sah: %d", p, w.Code)
		}
	}
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/backups/ls?name=20261117-023004&part=developer", "")
	for _, want := range []string{`"archive"`, `"path":"~/MacPanel/backup/staging/20261117-023004/developer.tar.gz"`, `"files":3`, `"size":30`, `"ok":true`, `"missing":false`} {
		if code != 200 || !strings.Contains(body, want) {
			t.Errorf("ls harus meneruskan %s: %d %s", want, code, body)
		}
	}
	before := o.Calls()
	for _, p := range []string{"a;id", "a$(id)", "a`id`", "a|b", "a>b", "a<b", "a\\b", "a\"b", "a*", "a?", "-x", "a/../b", "a\x00b", "a\nb", strings.Repeat("a", 301)} {
		if w := o.Do("GET", "/api/backups/ls?name=20261117-023004&part=developer&prefix="+url.QueryEscape(p), "", o.Cookie, "", nil); w.Code != 400 {
			t.Errorf("prefix %q harus ditolak: %d", p, w.Code)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil oleh input buruk: %s", o.Calls())
	}
}

func TestBackupBrowseReportsUnavailableArchiveAndNeverReturnsNullEntries(t *testing.T) {
	o := testenv.NewDB8Env(t)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/backups/ls?name=20250101-000000&part=developer", "")
	if code != 404 || !strings.Contains(body, "arsip tidak ada (disk lokasinya mungkin sedang tidak terpasang)") {
		t.Fatalf("arsip hilang harus 404 dengan penyebab yang jelas, bukan 502 generik: %d %s", code, body)
	}
	code, body = o.As(o.Cookie, o.Csrf, "GET", "/api/backups/ls?name=20250102-000000&part=developer", "")
	if code != 200 || !strings.Contains(body, `"entries":[]`) || strings.Contains(body, `"entries":null`) {
		t.Fatalf("entri kosong harus [] (UI memanggil .length): %d %s", code, body)
	}
}
