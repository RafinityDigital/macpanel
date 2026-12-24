package server_test

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// waitCall menunggu job latar memanggil lab. Batasnya 10 dtk (berhenti begitu terpanggil): di bawah
// `go test -race` seluruh paket, job bisa baru mulai setelah lebih dari 2 dtk, dan batas lama 2 dtk
// membuat TestCleanDockerBuildAllNeedsTypedAndConfirmCareful gagal acak.
func waitCall(t *testing.T, o interface{ Calls() string }, want string) bool {
	t.Helper()
	for i := 0; i < 200; i++ {
		if strings.Contains(o.Calls(), want) {
			return true
		}
		time.Sleep(50 * time.Millisecond)
	}
	return false
}

func TestCleanReadEndpoints(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/clean", ""); code != 200 || !strings.Contains(body, `"go-build"`) {
		t.Fatalf("GET /api/clean: %d %s", code, body)
	}
	if code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/mem", ""); code != 200 || !strings.Contains(body, "total_mb") {
		t.Fatalf("GET /api/mem: %d %s", code, body)
	}
}

func TestCleanPreviewDoesNotApply(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/preview", `{"ids":["go-build"]}`); code != 200 {
		t.Fatalf("preview: %d %s", code, body)
	}
	c := o.Calls()
	if !strings.Contains(c, "[clean][run][go-build]") || strings.Contains(c, "[--apply]") {
		t.Fatalf("pratinjau tidak boleh --apply: %q", c)
	}
}

func TestCleanRunBuildsFixedArgs(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.Stepup()
	code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["go-build","npm-cache"]}`)
	if code != 202 {
		t.Fatalf("run: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][run][go-build][npm-cache][--apply]") {
		t.Fatalf("argumen salah: %q", o.Calls())
	}
	if strings.Contains(o.Calls(), "[--confirm-careful]") {
		t.Fatal("tingkat Aman tidak boleh membawa --confirm-careful")
	}
}

func TestCleanCarefulRules(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	bad := []string{
		`{"ids":["bk:migrasi-x"]}`,
		`{"ids":["bk:migrasi-x"],"typed":"salah"}`,
		`{"ids":["bk:migrasi-x"],"typed":"bk:migrasi-x"}`,
		`{"ids":["bk:migrasi-x","go-build"],"typed":"migrasi-x"}`,
		`{"ids":["bk:migrasi-x","bk:unduh-mac"],"typed":"migrasi-x"}`,
	}
	for _, b := range bad {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", b); code != 400 {
			t.Errorf("harus 400: %s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[clean][run]") {
		t.Fatalf("tidak boleh ada panggilan: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["bk:migrasi-x"],"typed":"migrasi-x"}`); code != 202 {
		t.Fatalf("careful valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][run][bk:migrasi-x][--confirm-careful][--apply]") {
		t.Fatalf("argumen salah: %q", o.Calls())
	}
}

func TestCleanRejectsBadIDs(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, id := range []string{"--apply", "-x", "../etc", "a/b", "/etc/passwd", "a b", "", "x;rm", "bk:../a", "$(id)", strings.Repeat("a", 91), "bk:", "a..b"} {
		for _, p := range []string{"/api/clean/run", "/api/clean/preview"} {
			body := `{"ids":[` + jsonQ(id) + `],"typed":""}`
			if code, _ := o.As(o.Cookie, o.Csrf, "POST", p, body); code != 400 {
				t.Errorf("%s id %q -> %d, harus 400", p, id, code)
			}
		}
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":[]}`); code != 400 {
		t.Error("daftar kosong harus 400")
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["a","a"]}`); code != 400 {
		t.Error("id ganda harus 400")
	}
	if strings.Contains(o.Calls(), "[clean][run]") {
		t.Fatalf("masukan buruk sampai ke lab: %q", o.Calls())
	}
}

func jsonQ(s string) string {
	r := strings.NewReplacer(`\`, `\\`, `"`, `\"`)
	return `"` + r.Replace(s) + `"`
}

func TestCleanViewerAndTokenBlocked(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	for _, p := range []string{"/api/clean/scan", "/api/clean/preview", "/api/clean/run"} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", p, `{"ids":["go-build"]}`); code != 403 {
			t.Errorf("viewer %s -> %d, harus 403", p, code)
		}
	}
	if strings.Contains(o.Calls(), "[clean][run]") || strings.Contains(o.Calls(), "[clean][scan]") {
		t.Fatalf("viewer memicu lab: %q", o.Calls())
	}
}

func TestCleanRunNeedsStepUp(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, b := range []string{`{"ids":["go-build"]}`, `{"ids":["bk:migrasi-x"],"typed":"migrasi-x"}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", b); code != 403 {
			t.Errorf("tanpa step-up harus 403: %s -> %d", b, code)
		}
	}
	time.Sleep(150 * time.Millisecond)
	if strings.Contains(o.Calls(), "[--apply]") {
		t.Fatalf("lab dipanggil tanpa step-up: %q", o.Calls())
	}
}

func TestCleanExtraCarefulPrefixNeedsTyping(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.Stepup()
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["cx:hermes-backups"],"typed":"salah"}`); code != 400 {
		t.Fatalf("harus 400, dapat %d", code)
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["cx:hermes-backups","go-build"],"typed":"hermes-backups"}`); code != 400 {
		t.Fatal("careful tidak boleh digabung")
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["cx:hermes-backups"],"typed":"hermes-backups"}`); code != 202 {
		t.Fatal("valid harus 202")
	}
	if !waitCall(t, o, "[cx:hermes-backups][--confirm-careful][--apply]") {
		t.Fatalf("argumen salah: %q", o.Calls())
	}
}

func TestTailscaleStatusIsReadOnlyAndSanitised(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/tailscale", "")
	if code != 200 {
		t.Fatalf("%d %s", code, body)
	}
	var d struct {
		Tailnet struct {
			State  string   `json:"state"`
			Health []string `json:"health"`
			IP     string   `json:"ip"`
		} `json:"tailnet"`
	}
	if err := json.Unmarshal([]byte(body), &d); err != nil {
		t.Fatal(err)
	}
	if d.Tailnet.State != "NoState" || len(d.Tailnet.Health) != 3 || d.Tailnet.IP != "100.64.0.10" {
		t.Fatalf("nilai tidak dibatasi: %+v", d)
	}
	if !strings.Contains(o.Calls(), "CALL:[tailscale][status]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	// tidak ada rute tulis: panel tidak memegang root
	for _, p := range []string{"/api/tailscale/stop", "/api/tailscale/start", "/api/tailscale/uninstall"} {
		if c, _ := o.Post(p, `{}`); c != 404 && c != 405 {
			t.Errorf("%s harus tidak ada, dapat %d", p, c)
		}
	}
}

func TestCleanDetectedNeedsReviewAckAndBuildsFlag(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, b := range []string{
		`{"ids":["lc:org.removed.app"]}`,
		`{"ids":["lc:org.removed.app"],"review_ack":false}`,
		`{"ids":["lc:a","bk:migrasi-x"],"typed":"migrasi-x","review_ack":true}`,
		`{"ids":["lc:../x"],"review_ack":true}`,
		`{"ids":["lc:a/b"],"review_ack":true}`,
		`{"ids":["zz:a"],"review_ack":true}`,
		`{"ids":["lc:"],"review_ack":true}`,
	} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", b); code != 400 {
			t.Errorf("harus 400: %s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[clean][run]") {
		t.Fatalf("masukan buruk sampai ke lab: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["lc:org.removed.app","xc:tool","go-build"],"review_ack":true}`); code != 202 {
		t.Fatalf("valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][run][lc:org.removed.app][xc:tool][go-build][--confirm-review][--apply]") {
		t.Fatalf("argumen salah: %q", o.Calls())
	}
	if strings.Contains(o.Calls(), "--confirm-careful") {
		t.Fatal("cache terdeteksi tidak boleh membawa --confirm-careful")
	}
}

func TestCleanPreviewDetectedNeedsNoAck(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/preview", `{"ids":["lc:org.removed.app"]}`); code != 200 {
		t.Fatalf("pratinjau: %d %s", code, body)
	}
	if strings.Contains(o.Calls(), "--apply") || strings.Contains(o.Calls(), "--confirm-review") {
		t.Fatalf("pratinjau tidak boleh menghapus: %q", o.Calls())
	}
}

func TestCleanDockerBuildAllNeedsTypedAndConfirmCareful(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, b := range []string{`{"ids":["docker-build-all"]}`, `{"ids":["docker-build-all"],"typed":"docker"}`, `{"ids":["docker-build-all","go-build"],"typed":"docker-build-all"}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", b); code != 400 {
			t.Errorf("harus 400: %s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[clean][run]") {
		t.Fatalf("tidak boleh ada panggilan: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["docker-build-all"],"typed":"docker-build-all"}`); code != 202 {
		t.Fatalf("valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][run][docker-build-all][--confirm-careful][--apply]") {
		t.Fatalf("argumen salah: %q", o.Calls())
	}
}

func TestCleanHistoryAndWhitelistReadEndpoints(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/clean/history", "")
	if code != 200 || !strings.Contains(body, `"total_freed":3000`) || !strings.Contains(body, `"entries"`) {
		t.Fatalf("history: %d %s", code, body)
	}
	code, body = o.As(o.Cookie, o.Csrf, "GET", "/api/clean/whitelist", "")
	if code != 200 || !strings.Contains(body, `"ids":["go-build"]`) {
		t.Fatalf("whitelist: %d %s", code, body)
	}
	if !strings.Contains(o.Calls(), "[clean][history]") || !strings.Contains(o.Calls(), "[clean][whitelist][list]") {
		t.Fatalf("argumen: %q", o.Calls())
	}
}

func TestCleanProtectAddNeedsNoStepupRemoveDoes(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/whitelist", `{"id":"go-build","protect":true}`); code != 200 {
		t.Fatalf("tambah perlindungan: %d %s", code, body)
	}
	if !strings.Contains(o.Calls(), "[clean][whitelist][add][go-build]") {
		t.Fatalf("argumen tambah: %q", o.Calls())
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/whitelist", `{"id":"go-build","protect":false}`); code != 403 {
		t.Fatalf("cabut tanpa step-up harus 403, dapat %d", code)
	}
	if strings.Contains(o.Calls(), "[whitelist][remove]") {
		t.Fatalf("tidak boleh ada panggilan cabut: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/whitelist", `{"id":"go-build","protect":false}`); code != 200 {
		t.Fatalf("cabut dengan step-up: %d %s", code, body)
	}
	if !strings.Contains(o.Calls(), "[clean][whitelist][remove][go-build]") {
		t.Fatalf("argumen cabut: %q", o.Calls())
	}
	au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(au, "clean_protect") || !strings.Contains(au, "clean_unprotect") {
		t.Fatalf("audit harus mencatat kedua aksi: %.300s", au)
	}
}

func TestCleanProtectRejectsBadIDs(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.Stepup()
	for _, id := range []string{"", "../etc", "a b", "-x", "a/b", "x;rm", strings.Repeat("a", 200)} {
		for _, p := range []string{"true", "false"} {
			b := `{"id":` + testenv.JsonStr(id) + `,"protect":` + p + `}`
			if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/whitelist", b); code != 400 {
				t.Errorf("harus 400: %s -> %d", b, code)
			}
		}
	}
	if strings.Contains(o.Calls(), "[whitelist][") {
		t.Fatalf("id tidak sah tidak boleh sampai ke lab: %q", o.Calls())
	}
}

func TestCleanProtectNeedsAdminAndAuth(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, _ := o.As("", "", "POST", "/api/clean/whitelist", `{"id":"go-build","protect":true}`); code != 401 {
		t.Fatalf("tanpa login harus 401, dapat %d", code)
	}
	if code, _ := o.As("", "", "GET", "/api/clean/history", ""); code != 401 {
		t.Fatalf("history tanpa login harus 401, dapat %d", code)
	}
	if code, _ := o.As("", "", "GET", "/api/clean/whitelist", ""); code != 401 {
		t.Fatalf("whitelist tanpa login harus 401, dapat %d", code)
	}
}

func TestCleanProtectBlockedForViewer(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	for _, b := range []string{`{"id":"go-build","protect":true}`, `{"id":"go-build","protect":false}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/whitelist", b); code != 403 {
			t.Errorf("viewer %s -> %d, harus 403", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[whitelist][add]") || strings.Contains(o.Calls(), "[whitelist][remove]") {
		t.Fatalf("viewer memicu lab: %q", o.Calls())
	}
}

func TestCleanInstallersListAndTrash(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/clean/installers", ""); code != 200 || !strings.Contains(body, `"app.dmg"`) {
		t.Fatalf("GET installers: %d %s", code, body)
	}
	if !strings.Contains(o.Calls(), "[clean][installers][scan]") {
		t.Fatalf("argumen scan: %q", o.Calls())
	}
	good := `{"ids":["in:0123456789ab"]}`
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/installers/trash", good); code != 403 {
		t.Fatalf("tanpa step-up harus 403, dapat %d", code)
	}
	if strings.Contains(o.Calls(), "[installers][trash]") {
		t.Fatalf("tidak boleh ada panggilan trash: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/installers/trash", good); code != 202 {
		t.Fatalf("valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][installers][trash][in:0123456789ab][--apply]") {
		t.Fatalf("argumen trash: %q", o.Calls())
	}
}

func TestCleanInstallersTrashRejectsBadInput(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.Stepup()
	many := make([]string, 81)
	for i := range many {
		many[i] = fmt.Sprintf(`"in:%012x"`, i) // 81 id unik, supaya yang diuji benar-benar batas jumlah, bukan deteksi duplikat
	}
	bodies := []string{
		`{"ids":[]}`, `{}`, `{"ids":["in:0123456789ab","in:0123456789ab"]}`, `{"ids":["in:0123456789AB"]}`, `{"ids":["in:0123456789a"]}`,
		`{"ids":["in:0123456789abc"]}`, `{"ids":["../etc/passwd"]}`, `{"ids":["/path/to/Downloads/a.dmg"]}`, `{"ids":["go-build"]}`,
		`{"ids":["in:0123456789ab\n"]}`, `{"ids":[` + strings.Join(many, ",") + `]}`,
	}
	for _, b := range bodies {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/installers/trash", b); code != 400 {
			t.Errorf("harus 400: %.80s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[installers][trash]") {
		t.Fatalf("masukan tidak sah tidak boleh sampai ke lab: %q", o.Calls())
	}
}

func TestCleanInstallersViewerAndAnonymousBlocked(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, _ := o.As("", "", "GET", "/api/clean/installers", ""); code != 401 {
		t.Fatalf("anonim GET harus 401, dapat %d", code)
	}
	if code, _ := o.As("", "", "POST", "/api/clean/installers/trash", `{"ids":["in:0123456789ab"]}`); code != 401 {
		t.Fatalf("anonim POST harus 401, dapat %d", code)
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/installers/trash", `{"ids":["in:0123456789ab"]}`); code != 403 {
		t.Fatalf("viewer POST harus 403, dapat %d", code)
	}
	if strings.Contains(o.Calls(), "[installers][trash]") {
		t.Fatalf("viewer memicu lab: %q", o.Calls())
	}
}

func TestCleanLargeLastAndScan(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/clean/large", "")
	if code != 200 || !strings.Contains(body, `"large":null`) {
		t.Fatalf("GET: %d %s", code, body)
	}
	if !strings.Contains(o.Calls(), "[clean][large][last]") {
		t.Fatalf("argumen: %q", o.Calls())
	}
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/large/scan", `{}`); code != 202 {
		t.Fatalf("scan: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][large][scan]") {
		t.Fatalf("argumen scan: %q", o.Calls())
	}
	if strings.Contains(o.Calls(), "--apply") || strings.Contains(o.Calls(), "[clean][run]") {
		t.Fatalf("pencarian file besar tidak boleh menghapus: %q", o.Calls())
	}
}

func TestCleanLargeBlockedForViewerAndAnonymous(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, _ := o.As("", "", "GET", "/api/clean/large", ""); code != 401 {
		t.Fatalf("anonim GET harus 401, dapat %d", code)
	}
	if code, _ := o.As("", "", "POST", "/api/clean/large/scan", `{}`); code != 401 {
		t.Fatalf("anonim POST harus 401, dapat %d", code)
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/large/scan", `{}`); code != 403 {
		t.Fatalf("viewer POST harus 403, dapat %d", code)
	}
	if strings.Contains(o.Calls(), "[large][scan]") {
		t.Fatalf("viewer memicu lab: %q", o.Calls())
	}
}

func TestCleanPurgeLastScanAndRun(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/clean/purge", "")
	if code != 200 || !strings.Contains(body, `"purge":null`) || !strings.Contains(o.Calls(), "[clean][purge][last]") {
		t.Fatalf("GET: %d %s | %q", code, body, o.Calls())
	}
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/purge/scan", `{}`); code != 202 {
		t.Fatalf("scan: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][purge][scan]") {
		t.Fatalf("argumen scan: %q", o.Calls())
	}
	if strings.Contains(o.Calls(), "[purge][scan][--apply]") || strings.Contains(o.Calls(), "[purge][run]") {
		t.Fatalf("pencarian tidak boleh menghapus: %q", o.Calls())
	}
	good := `{"ids":["pg:0123456789ab"]}`
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/purge/run", good); code != 403 {
		t.Fatalf("tanpa step-up harus 403, dapat %d", code)
	}
	if strings.Contains(o.Calls(), "[purge][run]") {
		t.Fatalf("tanpa step-up tidak boleh ada panggilan run: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/purge/run", good); code != 202 {
		t.Fatalf("valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][purge][run][pg:0123456789ab][--apply]") {
		t.Fatalf("argumen run: %q", o.Calls())
	}
}

func TestCleanPurgeRunRejectsBadInput(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.Stepup()
	many := make([]string, 81)
	for i := range many {
		many[i] = fmt.Sprintf(`"pg:%012x"`, i)
	}
	bodies := []string{
		`{"ids":[]}`, `{}`, `{"ids":["pg:0123456789ab","pg:0123456789ab"]}`, `{"ids":["pg:0123456789AB"]}`, `{"ids":["pg:0123456789a"]}`,
		`{"ids":["pg:0123456789abc"]}`, `{"ids":["../etc/passwd"]}`, `{"ids":["/path/to/proj/node_modules"]}`, `{"ids":["in:0123456789ab"]}`,
		`{"ids":["pg:0123456789ab\n"]}`, `{"ids":["--apply"]}`, `{"ids":[` + strings.Join(many, ",") + `]}`,
	}
	for _, b := range bodies {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/purge/run", b); code != 400 {
			t.Errorf("harus 400: %.80s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[purge][run]") {
		t.Fatalf("masukan tidak sah tidak boleh sampai ke lab: %q", o.Calls())
	}
}

func TestCleanPurgeBlockedForViewerAndAnonymous(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, c := range [][2]string{{"GET", "/api/clean/purge"}, {"POST", "/api/clean/purge/scan"}, {"POST", "/api/clean/purge/run"}} {
		if code, _ := o.As("", "", c[0], c[1], `{"ids":["pg:0123456789ab"]}`); code != 401 {
			t.Fatalf("anonim %s %s harus 401, dapat %d", c[0], c[1], code)
		}
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	for _, p := range []string{"/api/clean/purge/scan", "/api/clean/purge/run"} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", p, `{"ids":["pg:0123456789ab"]}`); code != 403 {
			t.Fatalf("viewer POST %s harus 403, dapat %d", p, code)
		}
	}
	if strings.Contains(o.Calls(), "[purge][run]") || strings.Contains(o.Calls(), "[purge][scan]") {
		t.Fatalf("viewer memicu lab: %q", o.Calls())
	}
}

func TestCleanOptimizeReadAndAgentsAct(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/clean/optimize", "")
	if code != 200 || !strings.Contains(body, `"old.thing"`) || !strings.Contains(body, `"op:saved-state"`) {
		t.Fatalf("GET: %d %s", code, body)
	}
	if strings.Contains(o.Calls(), "--apply") || !strings.Contains(o.Calls(), "[clean][agents][scan]") || !strings.Contains(o.Calls(), "[clean][optimize][scan]") {
		t.Fatalf("GET harus hanya memindai: %q", o.Calls())
	}
	good := `{"action":"disable","ids":["la:0123456789ab"]}`
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/agents/act", good); code != 403 {
		t.Fatalf("tanpa step-up harus 403, dapat %d", code)
	}
	if strings.Contains(o.Calls(), "[agents][disable]") {
		t.Fatalf("tanpa step-up tidak boleh memanggil lab: %q", o.Calls())
	}
	o.Stepup()
	for _, act := range []string{"disable", "trash"} {
		if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/agents/act", `{"action":"`+act+`","ids":["la:0123456789ab"]}`); code != 202 {
			t.Fatalf("%s: %d %s", act, code, body)
		}
		if !waitCall(t, o, "[clean][agents]["+act+"][la:0123456789ab][--apply]") {
			t.Fatalf("argumen %s: %q", act, o.Calls())
		}
	}
}

func TestCleanAgentsAndOptimizeRejectBadInput(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.Stepup()
	many := make([]string, 81)
	for i := range many {
		many[i] = fmt.Sprintf(`"la:%012x"`, i)
	}
	agents := []string{
		`{"action":"delete","ids":["la:0123456789ab"]}`, `{"ids":["la:0123456789ab"]}`, `{"action":"disable","ids":[]}`,
		`{"action":"disable","ids":["la:0123456789ab","la:0123456789ab"]}`, `{"action":"disable","ids":["la:0123456789AB"]}`,
		`{"action":"disable","ids":["la:0123456789ab\n"]}`, `{"action":"disable","ids":["com.apple.x"]}`, `{"action":"disable","ids":["--apply"]}`,
		`{"action":"disable","ids":[` + strings.Join(many, ",") + `]}`,
	}
	for _, b := range agents {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/agents/act", b); code != 400 {
			t.Errorf("agents harus 400: %.80s -> %d", b, code)
		}
	}
	opt := []string{`{"ids":[]}`, `{}`, `{"ids":["op:evil"]}`, `{"ids":["op:ql-cache","op:ql-cache"]}`, `{"ids":["op:saved-state","op:ql-cache","op:saved-state"]}`, `{"ids":["../x"]}`, `{"ids":["--apply"]}`}
	for _, b := range opt {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/optimize/run", b); code != 400 {
			t.Errorf("optimize harus 400: %.80s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[agents][") && strings.Contains(o.Calls(), "--apply") || strings.Contains(o.Calls(), "[optimize][run]") {
		t.Fatalf("masukan tidak sah sampai ke lab: %q", o.Calls())
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/optimize/run", `{"ids":["op:saved-state","op:ql-cache"]}`); code != 202 {
		t.Fatalf("dua tugas sah harus 202, dapat %d", code)
	}
}

func TestCleanOptimizeBlockedForViewerAndAnonymous(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, c := range [][2]string{{"GET", "/api/clean/optimize"}, {"POST", "/api/clean/agents/act"}, {"POST", "/api/clean/optimize/run"}} {
		if code, _ := o.As("", "", c[0], c[1], `{"action":"disable","ids":["la:0123456789ab"]}`); code != 401 {
			t.Fatalf("anonim %s %s harus 401, dapat %d", c[0], c[1], code)
		}
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	for _, c := range [][2]string{{"/api/clean/agents/act", `{"action":"disable","ids":["la:0123456789ab"]}`}, {"/api/clean/optimize/run", `{"ids":["op:ql-cache"]}`}} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", c[0], c[1]); code != 403 {
			t.Fatalf("viewer POST %s harus 403, dapat %d", c[0], code)
		}
	}
	if strings.Contains(o.Calls(), "[agents][disable]") || strings.Contains(o.Calls(), "[optimize][run]") {
		t.Fatalf("viewer memicu lab: %q", o.Calls())
	}
}

func TestCleanOptimizeRunNeedsStepupAndPassesApplyAndShape(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/optimize/run", `{"ids":["op:ql-cache"]}`); code != 403 {
		t.Fatalf("tanpa step-up harus 403, dapat %d", code)
	}
	if strings.Contains(o.Calls(), "[optimize][run]") {
		t.Fatalf("tanpa step-up tidak boleh memanggil lab: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/optimize/run", `{"ids":["op:saved-state","op:ql-cache"]}`); code != 202 {
		t.Fatalf("%d %s", code, body)
	}
	if !waitCall(t, o, "[clean][optimize][run][op:saved-state][op:ql-cache][--apply]") {
		t.Fatalf("argumen: %q", o.Calls())
	}
}

func TestCleanOptimizeGetKeepsAgentsAndTasksSeparate(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	_, body := o.As(o.Cookie, o.Csrf, "GET", "/api/clean/optimize", "")
	var v struct {
		Agents   struct{ Rows []struct{ Label string } } `json:"agents"`
		Optimize struct{ Tasks []struct{ ID string } }   `json:"optimize"`
	}
	if err := json.Unmarshal([]byte(body), &v); err != nil || len(v.Agents.Rows) != 1 || v.Agents.Rows[0].Label != "old.thing" || len(v.Optimize.Tasks) != 2 || v.Optimize.Tasks[0].ID != "op:saved-state" {
		t.Fatalf("bentuk jawaban salah: %v %s", err, body)
	}
}

func TestCleanAppsLastScanAndRemove(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/clean/apps", "")
	if code != 200 || !strings.Contains(body, `"apps":null`) || !strings.Contains(o.Calls(), "[clean][apps][last]") {
		t.Fatalf("GET: %d %s | %q", code, body, o.Calls())
	}
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/apps/scan", `{}`); code != 202 {
		t.Fatalf("scan: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][apps][scan]") {
		t.Fatalf("argumen scan: %q", o.Calls())
	}
	if strings.Contains(o.Calls(), "[apps][remove]") {
		t.Fatalf("pencarian tidak boleh menghapus: %q", o.Calls())
	}
	good := `{"ids":["ap:0123456789ab"]}`
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/apps/remove", good); code != 403 {
		t.Fatalf("tanpa step-up harus 403, dapat %d", code)
	}
	if strings.Contains(o.Calls(), "[apps][remove]") {
		t.Fatalf("tanpa step-up tidak boleh memanggil lab: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/apps/remove", good); code != 202 {
		t.Fatalf("valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][apps][remove][ap:0123456789ab][--apply]") {
		t.Fatalf("argumen remove: %q", o.Calls())
	}
}

func TestCleanAppsRemoveRejectsBadInput(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.Stepup()
	many := make([]string, 11)
	for i := range many {
		many[i] = fmt.Sprintf(`"ap:%012x"`, i)
	}
	bodies := []string{
		`{"ids":[]}`, `{}`, `{"ids":["ap:0123456789ab","ap:0123456789ab"]}`, `{"ids":["ap:0123456789AB"]}`, `{"ids":["ap:0123456789a"]}`,
		`{"ids":["ap:0123456789abc"]}`, `{"ids":["../Applications/X.app"]}`, `{"ids":["/Applications/Safari.app"]}`, `{"ids":["in:0123456789ab"]}`,
		`{"ids":["ap:0123456789ab\n"]}`, `{"ids":["--apply"]}`, `{"ids":[` + strings.Join(many, ",") + `]}`,
	}
	for _, b := range bodies {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/apps/remove", b); code != 400 {
			t.Errorf("harus 400: %.80s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[apps][remove]") {
		t.Fatalf("masukan tidak sah sampai ke lab: %q", o.Calls())
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/apps/remove", `{"ids":[`+strings.Join(many[:10], ",")+`]}`); code != 202 {
		t.Fatalf("tepat 10 id sah harus 202, dapat %d", code)
	}
}

func TestCleanAppsBlockedForViewerAndAnonymous(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, c := range [][2]string{{"GET", "/api/clean/apps"}, {"POST", "/api/clean/apps/scan"}, {"POST", "/api/clean/apps/remove"}} {
		if code, _ := o.As("", "", c[0], c[1], `{"ids":["ap:0123456789ab"]}`); code != 401 {
			t.Fatalf("anonim %s %s harus 401, dapat %d", c[0], c[1], code)
		}
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	for _, p := range []string{"/api/clean/apps/scan", "/api/clean/apps/remove"} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", p, `{"ids":["ap:0123456789ab"]}`); code != 403 {
			t.Fatalf("viewer POST %s harus 403, dapat %d", p, code)
		}
	}
	if strings.Contains(o.Calls(), "[apps][remove]") || strings.Contains(o.Calls(), "[apps][scan]") {
		t.Fatalf("viewer memicu lab: %q", o.Calls())
	}
}
