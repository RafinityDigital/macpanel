package server_test

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// waitCall waits for the background job to call lab. The limit is 10 s (it stops as soon as the call is there): with `go test -race` over all packages the job
// may start only after more than 2 s, and the old limit of 2 s made TestCleanDockerBuildAllNeedsTypedAndConfirmCareful fail at random.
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
		t.Fatalf("the preview must not use --apply: %q", c)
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
		t.Fatalf("wrong arguments: %q", o.Calls())
	}
	if strings.Contains(o.Calls(), "[--confirm-careful]") {
		t.Fatal("the Safe level must not carry --confirm-careful")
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
			t.Errorf("should give 400: %s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[clean][run]") {
		t.Fatalf("there must be no call: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["bk:migrasi-x"],"typed":"migrasi-x"}`); code != 202 {
		t.Fatalf("careful valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][run][bk:migrasi-x][--confirm-careful][--apply]") {
		t.Fatalf("wrong arguments: %q", o.Calls())
	}
}

func TestCleanRejectsBadIDs(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, id := range []string{"--apply", "-x", "../etc", "a/b", "/etc/passwd", "a b", "", "x;rm", "bk:../a", "$(id)", strings.Repeat("a", 91), "bk:", "a..b"} {
		for _, p := range []string{"/api/clean/run", "/api/clean/preview"} {
			body := `{"ids":[` + jsonQ(id) + `],"typed":""}`
			if code, _ := o.As(o.Cookie, o.Csrf, "POST", p, body); code != 400 {
				t.Errorf("%s id %q -> %d, should be 400", p, id, code)
			}
		}
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":[]}`); code != 400 {
		t.Error("an empty list should give 400")
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["a","a"]}`); code != 400 {
		t.Error("a duplicate id should give 400")
	}
	if strings.Contains(o.Calls(), "[clean][run]") {
		t.Fatalf("bad input reached lab: %q", o.Calls())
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
			t.Errorf("viewer %s -> %d, should be 403", p, code)
		}
	}
	if strings.Contains(o.Calls(), "[clean][run]") || strings.Contains(o.Calls(), "[clean][scan]") {
		t.Fatalf("a viewer triggered lab: %q", o.Calls())
	}
}

func TestCleanRunNeedsStepUp(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, b := range []string{`{"ids":["go-build"]}`, `{"ids":["bk:migrasi-x"],"typed":"migrasi-x"}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", b); code != 403 {
			t.Errorf("should give 403 without step-up: %s -> %d", b, code)
		}
	}
	time.Sleep(150 * time.Millisecond)
	if strings.Contains(o.Calls(), "[--apply]") {
		t.Fatalf("lab was called without step-up: %q", o.Calls())
	}
}

func TestCleanExtraCarefulPrefixNeedsTyping(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.Stepup()
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["cx:hermes-backups"],"typed":"salah"}`); code != 400 {
		t.Fatalf("should give 400, got %d", code)
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["cx:hermes-backups","go-build"],"typed":"hermes-backups"}`); code != 400 {
		t.Fatal("careful must not be combined")
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["cx:hermes-backups"],"typed":"hermes-backups"}`); code != 202 {
		t.Fatal("valid should give 202")
	}
	if !waitCall(t, o, "[cx:hermes-backups][--confirm-careful][--apply]") {
		t.Fatalf("wrong arguments: %q", o.Calls())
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
		t.Fatalf("the values are not limited: %+v", d)
	}
	if !strings.Contains(o.Calls(), "CALL:[tailscale][status]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	// there is no write route: the panel does not hold root
	for _, p := range []string{"/api/tailscale/stop", "/api/tailscale/start", "/api/tailscale/uninstall"} {
		if c, _ := o.Post(p, `{}`); c != 404 && c != 405 {
			t.Errorf("%s should not exist, got %d", p, c)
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
			t.Errorf("should give 400: %s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[clean][run]") {
		t.Fatalf("bad input reached lab: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["lc:org.removed.app","xc:tool","go-build"],"review_ack":true}`); code != 202 {
		t.Fatalf("valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][run][lc:org.removed.app][xc:tool][go-build][--confirm-review][--apply]") {
		t.Fatalf("wrong arguments: %q", o.Calls())
	}
	if strings.Contains(o.Calls(), "--confirm-careful") {
		t.Fatal("a detected cache must not carry --confirm-careful")
	}
}

func TestCleanPreviewDetectedNeedsNoAck(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/preview", `{"ids":["lc:org.removed.app"]}`); code != 200 {
		t.Fatalf("preview: %d %s", code, body)
	}
	if strings.Contains(o.Calls(), "--apply") || strings.Contains(o.Calls(), "--confirm-review") {
		t.Fatalf("the preview must not delete: %q", o.Calls())
	}
}

func TestCleanDockerBuildAllNeedsTypedAndConfirmCareful(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, b := range []string{`{"ids":["docker-build-all"]}`, `{"ids":["docker-build-all"],"typed":"docker"}`, `{"ids":["docker-build-all","go-build"],"typed":"docker-build-all"}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", b); code != 400 {
			t.Errorf("should give 400: %s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[clean][run]") {
		t.Fatalf("there must be no call: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/run", `{"ids":["docker-build-all"],"typed":"docker-build-all"}`); code != 202 {
		t.Fatalf("valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][run][docker-build-all][--confirm-careful][--apply]") {
		t.Fatalf("wrong arguments: %q", o.Calls())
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
		t.Fatalf("arguments: %q", o.Calls())
	}
}

func TestCleanProtectAddNeedsNoStepupRemoveDoes(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/whitelist", `{"id":"go-build","protect":true}`); code != 200 {
		t.Fatalf("adding protection: %d %s", code, body)
	}
	if !strings.Contains(o.Calls(), "[clean][whitelist][add][go-build]") {
		t.Fatalf("arguments for adding: %q", o.Calls())
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/whitelist", `{"id":"go-build","protect":false}`); code != 403 {
		t.Fatalf("removing without step-up should give 403, got %d", code)
	}
	if strings.Contains(o.Calls(), "[whitelist][remove]") {
		t.Fatalf("there must be no remove call: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/whitelist", `{"id":"go-build","protect":false}`); code != 200 {
		t.Fatalf("removing with step-up: %d %s", code, body)
	}
	if !strings.Contains(o.Calls(), "[clean][whitelist][remove][go-build]") {
		t.Fatalf("arguments for removing: %q", o.Calls())
	}
	au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(au, "clean_protect") || !strings.Contains(au, "clean_unprotect") {
		t.Fatalf("the audit should record both actions: %.300s", au)
	}
}

func TestCleanProtectRejectsBadIDs(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.Stepup()
	for _, id := range []string{"", "../etc", "a b", "-x", "a/b", "x;rm", strings.Repeat("a", 200)} {
		for _, p := range []string{"true", "false"} {
			b := `{"id":` + testenv.JsonStr(id) + `,"protect":` + p + `}`
			if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/whitelist", b); code != 400 {
				t.Errorf("should give 400: %s -> %d", b, code)
			}
		}
	}
	if strings.Contains(o.Calls(), "[whitelist][") {
		t.Fatalf("an invalid id must not reach lab: %q", o.Calls())
	}
}

func TestCleanProtectNeedsAdminAndAuth(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, _ := o.As("", "", "POST", "/api/clean/whitelist", `{"id":"go-build","protect":true}`); code != 401 {
		t.Fatalf("should give 401 without login, got %d", code)
	}
	if code, _ := o.As("", "", "GET", "/api/clean/history", ""); code != 401 {
		t.Fatalf("history without login should give 401, got %d", code)
	}
	if code, _ := o.As("", "", "GET", "/api/clean/whitelist", ""); code != 401 {
		t.Fatalf("whitelist without login should give 401, got %d", code)
	}
}

func TestCleanProtectBlockedForViewer(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	for _, b := range []string{`{"id":"go-build","protect":true}`, `{"id":"go-build","protect":false}`} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/whitelist", b); code != 403 {
			t.Errorf("viewer %s -> %d, should be 403", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[whitelist][add]") || strings.Contains(o.Calls(), "[whitelist][remove]") {
		t.Fatalf("a viewer triggered lab: %q", o.Calls())
	}
}

func TestCleanInstallersListAndTrash(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/clean/installers", ""); code != 200 || !strings.Contains(body, `"app.dmg"`) {
		t.Fatalf("GET installers: %d %s", code, body)
	}
	if !strings.Contains(o.Calls(), "[clean][installers][scan]") {
		t.Fatalf("scan arguments: %q", o.Calls())
	}
	good := `{"ids":["in:0123456789ab"]}`
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/installers/trash", good); code != 403 {
		t.Fatalf("should give 403 without step-up, got %d", code)
	}
	if strings.Contains(o.Calls(), "[installers][trash]") {
		t.Fatalf("there must be no trash call: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/installers/trash", good); code != 202 {
		t.Fatalf("valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][installers][trash][in:0123456789ab][--apply]") {
		t.Fatalf("trash arguments: %q", o.Calls())
	}
}

func TestCleanInstallersTrashRejectsBadInput(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.Stepup()
	many := make([]string, 81)
	for i := range many {
		many[i] = fmt.Sprintf(`"in:%012x"`, i) // 81 unique ids, so that the test really hits the count limit and not the duplicate check
	}
	bodies := []string{
		`{"ids":[]}`, `{}`, `{"ids":["in:0123456789ab","in:0123456789ab"]}`, `{"ids":["in:0123456789AB"]}`, `{"ids":["in:0123456789a"]}`,
		`{"ids":["in:0123456789abc"]}`, `{"ids":["../etc/passwd"]}`, `{"ids":["/path/to/Downloads/a.dmg"]}`, `{"ids":["go-build"]}`,
		`{"ids":["in:0123456789ab\n"]}`, `{"ids":[` + strings.Join(many, ",") + `]}`,
	}
	for _, b := range bodies {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/installers/trash", b); code != 400 {
			t.Errorf("should give 400: %.80s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[installers][trash]") {
		t.Fatalf("invalid input must not reach lab: %q", o.Calls())
	}
}

func TestCleanInstallersViewerAndAnonymousBlocked(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, _ := o.As("", "", "GET", "/api/clean/installers", ""); code != 401 {
		t.Fatalf("anonymous GET should give 401, got %d", code)
	}
	if code, _ := o.As("", "", "POST", "/api/clean/installers/trash", `{"ids":["in:0123456789ab"]}`); code != 401 {
		t.Fatalf("anonymous POST should give 401, got %d", code)
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/installers/trash", `{"ids":["in:0123456789ab"]}`); code != 403 {
		t.Fatalf("viewer POST should give 403, got %d", code)
	}
	if strings.Contains(o.Calls(), "[installers][trash]") {
		t.Fatalf("a viewer triggered lab: %q", o.Calls())
	}
}

func TestCleanLargeLastAndScan(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/clean/large", "")
	if code != 200 || !strings.Contains(body, `"large":null`) {
		t.Fatalf("GET: %d %s", code, body)
	}
	if !strings.Contains(o.Calls(), "[clean][large][last]") {
		t.Fatalf("arguments: %q", o.Calls())
	}
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/large/scan", `{}`); code != 202 {
		t.Fatalf("scan: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][large][scan]") {
		t.Fatalf("scan arguments: %q", o.Calls())
	}
	if strings.Contains(o.Calls(), "--apply") || strings.Contains(o.Calls(), "[clean][run]") {
		t.Fatalf("the search for large files must not delete: %q", o.Calls())
	}
}

func TestCleanLargeBlockedForViewerAndAnonymous(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, _ := o.As("", "", "GET", "/api/clean/large", ""); code != 401 {
		t.Fatalf("anonymous GET should give 401, got %d", code)
	}
	if code, _ := o.As("", "", "POST", "/api/clean/large/scan", `{}`); code != 401 {
		t.Fatalf("anonymous POST should give 401, got %d", code)
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/large/scan", `{}`); code != 403 {
		t.Fatalf("viewer POST should give 403, got %d", code)
	}
	if strings.Contains(o.Calls(), "[large][scan]") {
		t.Fatalf("a viewer triggered lab: %q", o.Calls())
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
		t.Fatalf("scan arguments: %q", o.Calls())
	}
	if strings.Contains(o.Calls(), "[purge][scan][--apply]") || strings.Contains(o.Calls(), "[purge][run]") {
		t.Fatalf("the search must not delete: %q", o.Calls())
	}
	good := `{"ids":["pg:0123456789ab"]}`
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/purge/run", good); code != 403 {
		t.Fatalf("should give 403 without step-up, got %d", code)
	}
	if strings.Contains(o.Calls(), "[purge][run]") {
		t.Fatalf("there must be no run call without step-up: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/purge/run", good); code != 202 {
		t.Fatalf("valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][purge][run][pg:0123456789ab][--apply]") {
		t.Fatalf("run arguments: %q", o.Calls())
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
			t.Errorf("should give 400: %.80s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[purge][run]") {
		t.Fatalf("invalid input must not reach lab: %q", o.Calls())
	}
}

func TestCleanPurgeBlockedForViewerAndAnonymous(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, c := range [][2]string{{"GET", "/api/clean/purge"}, {"POST", "/api/clean/purge/scan"}, {"POST", "/api/clean/purge/run"}} {
		if code, _ := o.As("", "", c[0], c[1], `{"ids":["pg:0123456789ab"]}`); code != 401 {
			t.Fatalf("anonymous %s %s should give 401, got %d", c[0], c[1], code)
		}
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	for _, p := range []string{"/api/clean/purge/scan", "/api/clean/purge/run"} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", p, `{"ids":["pg:0123456789ab"]}`); code != 403 {
			t.Fatalf("viewer POST %s should give 403, got %d", p, code)
		}
	}
	if strings.Contains(o.Calls(), "[purge][run]") || strings.Contains(o.Calls(), "[purge][scan]") {
		t.Fatalf("a viewer triggered lab: %q", o.Calls())
	}
}

func TestCleanOptimizeReadAndAgentsAct(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/clean/optimize", "")
	if code != 200 || !strings.Contains(body, `"old.thing"`) || !strings.Contains(body, `"op:saved-state"`) {
		t.Fatalf("GET: %d %s", code, body)
	}
	if strings.Contains(o.Calls(), "--apply") || !strings.Contains(o.Calls(), "[clean][agents][scan]") || !strings.Contains(o.Calls(), "[clean][optimize][scan]") {
		t.Fatalf("GET should only scan: %q", o.Calls())
	}
	good := `{"action":"disable","ids":["la:0123456789ab"]}`
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/agents/act", good); code != 403 {
		t.Fatalf("should give 403 without step-up, got %d", code)
	}
	if strings.Contains(o.Calls(), "[agents][disable]") {
		t.Fatalf("must not call lab without step-up: %q", o.Calls())
	}
	o.Stepup()
	for _, act := range []string{"disable", "trash"} {
		if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/agents/act", `{"action":"`+act+`","ids":["la:0123456789ab"]}`); code != 202 {
			t.Fatalf("%s: %d %s", act, code, body)
		}
		if !waitCall(t, o, "[clean][agents]["+act+"][la:0123456789ab][--apply]") {
			t.Fatalf("arguments of %s: %q", act, o.Calls())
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
			t.Errorf("agents should give 400: %.80s -> %d", b, code)
		}
	}
	opt := []string{`{"ids":[]}`, `{}`, `{"ids":["op:evil"]}`, `{"ids":["op:ql-cache","op:ql-cache"]}`, `{"ids":["op:saved-state","op:ql-cache","op:saved-state"]}`, `{"ids":["../x"]}`, `{"ids":["--apply"]}`}
	for _, b := range opt {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/optimize/run", b); code != 400 {
			t.Errorf("optimize should give 400: %.80s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[agents][") && strings.Contains(o.Calls(), "--apply") || strings.Contains(o.Calls(), "[optimize][run]") {
		t.Fatalf("invalid input reached lab: %q", o.Calls())
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/optimize/run", `{"ids":["op:saved-state","op:ql-cache"]}`); code != 202 {
		t.Fatalf("two valid tasks should give 202, got %d", code)
	}
}

func TestCleanOptimizeBlockedForViewerAndAnonymous(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, c := range [][2]string{{"GET", "/api/clean/optimize"}, {"POST", "/api/clean/agents/act"}, {"POST", "/api/clean/optimize/run"}} {
		if code, _ := o.As("", "", c[0], c[1], `{"action":"disable","ids":["la:0123456789ab"]}`); code != 401 {
			t.Fatalf("anonymous %s %s should give 401, got %d", c[0], c[1], code)
		}
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	for _, c := range [][2]string{{"/api/clean/agents/act", `{"action":"disable","ids":["la:0123456789ab"]}`}, {"/api/clean/optimize/run", `{"ids":["op:ql-cache"]}`}} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", c[0], c[1]); code != 403 {
			t.Fatalf("viewer POST %s should give 403, got %d", c[0], code)
		}
	}
	if strings.Contains(o.Calls(), "[agents][disable]") || strings.Contains(o.Calls(), "[optimize][run]") {
		t.Fatalf("a viewer triggered lab: %q", o.Calls())
	}
}

func TestCleanOptimizeRunNeedsStepupAndPassesApplyAndShape(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/optimize/run", `{"ids":["op:ql-cache"]}`); code != 403 {
		t.Fatalf("should give 403 without step-up, got %d", code)
	}
	if strings.Contains(o.Calls(), "[optimize][run]") {
		t.Fatalf("must not call lab without step-up: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/optimize/run", `{"ids":["op:saved-state","op:ql-cache"]}`); code != 202 {
		t.Fatalf("%d %s", code, body)
	}
	if !waitCall(t, o, "[clean][optimize][run][op:saved-state][op:ql-cache][--apply]") {
		t.Fatalf("arguments: %q", o.Calls())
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
		t.Fatalf("the shape of the response is wrong: %v %s", err, body)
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
		t.Fatalf("scan arguments: %q", o.Calls())
	}
	if strings.Contains(o.Calls(), "[apps][remove]") {
		t.Fatalf("the search must not delete: %q", o.Calls())
	}
	good := `{"ids":["ap:0123456789ab"]}`
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/apps/remove", good); code != 403 {
		t.Fatalf("should give 403 without step-up, got %d", code)
	}
	if strings.Contains(o.Calls(), "[apps][remove]") {
		t.Fatalf("must not call lab without step-up: %q", o.Calls())
	}
	o.Stepup()
	if code, body := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/apps/remove", good); code != 202 {
		t.Fatalf("valid: %d %s", code, body)
	}
	if !waitCall(t, o, "[clean][apps][remove][ap:0123456789ab][--apply]") {
		t.Fatalf("remove arguments: %q", o.Calls())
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
			t.Errorf("should give 400: %.80s -> %d", b, code)
		}
	}
	if strings.Contains(o.Calls(), "[apps][remove]") {
		t.Fatalf("invalid input reached lab: %q", o.Calls())
	}
	if code, _ := o.As(o.Cookie, o.Csrf, "POST", "/api/clean/apps/remove", `{"ids":[`+strings.Join(many[:10], ",")+`]}`); code != 202 {
		t.Fatalf("exactly 10 valid ids should give 202, got %d", code)
	}
}

func TestCleanAppsBlockedForViewerAndAnonymous(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	for _, c := range [][2]string{{"GET", "/api/clean/apps"}, {"POST", "/api/clean/apps/scan"}, {"POST", "/api/clean/apps/remove"}} {
		if code, _ := o.As("", "", c[0], c[1], `{"ids":["ap:0123456789ab"]}`); code != 401 {
			t.Fatalf("anonymous %s %s should give 401, got %d", c[0], c[1], code)
		}
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	o.Stepup()
	for _, p := range []string{"/api/clean/apps/scan", "/api/clean/apps/remove"} {
		if code, _ := o.As(o.Cookie, o.Csrf, "POST", p, `{"ids":["ap:0123456789ab"]}`); code != 403 {
			t.Fatalf("viewer POST %s should give 403, got %d", p, code)
		}
	}
	if strings.Contains(o.Calls(), "[apps][remove]") || strings.Contains(o.Calls(), "[apps][scan]") {
		t.Fatalf("a viewer triggered lab: %q", o.Calls())
	}
}
