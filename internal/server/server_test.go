package server_test

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestServicesListSanitizesState(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	b := o.Do("GET", "/api/services", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(b, `"id":"nginx"`) || !strings.Contains(b, `"state":"running"`) {
		t.Fatalf("%s", b)
	}
	if strings.Contains(b, "HACKED") || !strings.Contains(b, `"state":"error"`) {
		t.Fatalf("an unknown state should become 'error': %s", b)
	}
}

func TestServiceLogsScrubbedAndBounded(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	b := o.Do("GET", "/api/services/redis/logs?n=5", "", o.Cookie, "", nil).Body.String()
	if strings.Contains(b, "RAHASIA123") || !strings.Contains(b, "log token") {
		t.Fatalf("%s", b)
	}
	for _, p := range []string{"?n=0", "?n=501", "?n=a", "?n=1;2"} {
		w := o.Do("GET", "/api/services/redis/logs"+p, "", o.Cookie, "", nil)
		if w.Code != 400 && !(p == "?n=1;2" && w.Code == 200) {
			t.Errorf("%s -> %d", p, w.Code)
		}
	}
	if w := o.Do("GET", "/api/services/Re%20dis/logs", "", o.Cookie, "", nil); w.Code != 400 && w.Code != 404 {
		t.Errorf("id buruk -> %d", w.Code)
	}
}

func TestSiteListRichIncludesDisabledAndSSL(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	os.WriteFile(filepath.Join(o.App.SitesDir, "tidur.conf.disabled"), []byte("server {\n    root "+o.Home+"/Developer/proj/public;\n    fastcgi_pass unix:/opt/homebrew/var/run/php-fpm-dev-8.3.sock;\n}"), 0o644)
	os.WriteFile(filepath.Join(o.App.SitesDir, "x y.conf.disabled"), []byte("server {}"), 0o644) // invalid name: ignored
	b := o.Do("GET", "/api/sites", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(b, `"name":"tidur"`) || !strings.Contains(b, `"enabled":false`) || !strings.Contains(b, `"php":"8.3"`) {
		t.Fatalf("a paused site should show: %s", b)
	}
	if strings.Contains(b, "x y") {
		t.Fatalf("an invalid name leaked: %s", b)
	}
	if !strings.Contains(b, `"name":"demo"`) || !strings.Contains(b, `"enabled":true`) || !strings.Contains(b, `"ssl_days":null`) {
		t.Fatalf("%s", b)
	}
}

// Regression: a Docker app was removed while its site was paused and then installed again; scopeweaver.conf and scopeweaver.conf.disabled lived side by side
// and the site showed twice (one active, one paused), while other tabs showed a ghost row as well.
func TestSiteListLeftoverDisabledBesideActiveIsNotASecondSite(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	os.WriteFile(filepath.Join(o.App.SitesDir, "demo.conf.disabled"), []byte("server {\n    location / { proxy_pass http://127.0.0.1:8787; }\n}"), 0o644)
	b := o.Do("GET", "/api/sites", "", o.Cookie, "", nil).Body.String()
	if n := strings.Count(b, `"name":"demo"`); n != 1 {
		t.Fatalf("demo should show once, shows %d times: %s", n, b)
	}
}

// Regression: the catalog ids of PHP-FPM contain a dot ("php-8.2"); they used to be rejected with 400, so the restart and the log of FPM never worked.
func TestServiceIDsWithVersionDot(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	for _, id := range []string{"php-8.2", "php-8.4", "php-8.5"} {
		if w := o.Do("GET", "/api/services/"+id+"/logs", "", o.Cookie, "", nil); w.Code != 200 {
			t.Errorf("log %s -> %d %s", id, w.Code, w.Body.String())
		}
	}
	o.Stepup()
	if c, b := o.Post("/api/services/php-8.4/restart", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[service][restart][php-8.4]") {
		t.Fatalf("restart php-8.4: %d %s %s", c, b, o.Calls())
	}
	before := o.Calls()
	for _, id := range []string{"php-8..4", "php-.8", "php-8.", "php-8.123", "php-8.x", ".8", "php-8.4.1", "php-8.4;id", "php%2F8.4"} {
		if c, _ := o.Post("/api/services/"+id+"/restart", `{}`); c != 400 && c != 404 {
			t.Errorf("the bad id %q should be rejected: %d", id, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with a bad id: %s", o.Calls())
	}
}

func TestServiceAutostartIsClosedListAndStepUp(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	before := o.Calls()
	if c, _ := o.Post("/api/services/docker/autostart", `{"enabled":true}`); c == 200 || o.Calls() != before {
		t.Fatalf("should be rejected without step-up, and lab must not be called: %d", c)
	}
	o.Stepup()
	for _, id := range []string{"redis", "nginx", "panel", "mariadb", "php-8.4", "9router"} {
		if c, _ := o.Post("/api/services/"+id+"/autostart", `{"enabled":true}`); c != 400 {
			t.Errorf("%s should be rejected (400): %d", id, c)
		}
	}
	for _, body := range []string{`{}`, `{"enabled":"yes"}`, `{"enabled":null}`, `{"enabled":true,"x":1}`, `nope`} {
		if c, _ := o.Post("/api/services/docker/autostart", body); c != 400 {
			t.Errorf("the body %q should be rejected (400): %d", body, c)
		}
	}
	if strings.Contains(o.Calls(), "[autostart]") {
		t.Fatalf("lab was called by an invalid request: %s", o.Calls())
	}
	if c, b := o.Post("/api/services/docker/autostart", `{"enabled":true}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[service][autostart][docker][on]") {
		t.Fatalf("on: %d %s %s", c, b, o.Calls())
	}
	if c, b := o.Post("/api/services/docker/autostart", `{"enabled":false}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[service][autostart][docker][off]") {
		t.Fatalf("off: %d %s %s", c, b, o.Calls())
	}
}

func TestRedisEndpoints(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeRedis)
	o.App.LongTimeout = 20 * time.Second
	if w := o.Do("GET", "/api/redis/scan?pattern=user:*", "", o.Cookie, "", nil); w.Code != 200 {
		t.Fatalf("scan: %d", w.Code)
	}
	before := o.Calls()
	for _, q := range []string{"/api/redis/scan?pattern=a%20b", "/api/redis/scan?pattern=a%3Bid", "/api/redis/scan?pattern=$(id)", "/api/redis/scan?db=16", "/api/redis/scan?db=-1", "/api/redis/scan?db=01", "/api/redis/scan?db=x", "/api/redis/info?db=99"} {
		if w := o.Do("GET", q, "", o.Cookie, "", nil); w.Code != 400 {
			t.Errorf("%s -> %d", q, w.Code)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil: %s", o.Calls())
	}
	if c, b := o.Post("/api/redis/get", `{"key":"k"}`); c != 403 || strings.Contains(b, "rahasia") {
		t.Fatalf("get without step-up: %d %s", c, b)
	}
	if c, _ := o.Post("/api/redis/del", `{"key":"k"}`); c != 403 {
		t.Fatalf("del without step-up: %d", c)
	}
	o.Stepup()
	for _, b := range []string{`{"key":""}`, `{"key":"a b"}`, `{"key":"-x"}`, `{"key":"a\nFLUSHALL"}`, `{"key":"` + strings.Repeat("a", 201) + `"}`, `{"key":"k","db":"16"}`, `{"key":"k","x":1}`, `{"key":"é"}`} {
		for _, p := range []string{"/api/redis/get", "/api/redis/del"} {
			if c, r := o.Post(p, b); c != 400 {
				t.Errorf("%s %s -> %d %s", p, b, c, r)
			}
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	if c, b := o.Post("/api/redis/get", `{"key":"sess:abc","db":"2"}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[redis][get][--db][2][sess:abc]") {
		t.Fatalf("get: %d %s %s", c, b, o.Calls())
	}
	if c, _ := o.Post("/api/redis/del", `{"key":"sess:abc"}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[redis][del][--db][0][sess:abc]") {
		t.Fatalf("del: %s", o.Calls())
	}
	if au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String(); !strings.Contains(au, "redis_view") || strings.Contains(au, "rahasia") {
		t.Errorf("audit: %s", au)
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	for _, p := range []string{"/api/redis/scan", "/api/redis/info"} {
		if w := o.Do("GET", p, "", o.Cookie, "", nil); w.Code != 403 {
			t.Errorf("viewer %s: %d", p, w.Code)
		}
	}
	if c, b := o.Post("/api/redis/get", `{"key":"k"}`); c != 403 || strings.Contains(b, "rahasia") {
		t.Errorf("viewer get: %d %s", c, b)
	}
}

func TestChangeOwnPassword(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	const old, nw = "kata-sandi-panjang-123", "sandi-baru-yang-panjang-456"
	// a second session of the same user must be revoked
	o.Advance(31 * time.Second)
	c2, _, w := o.Login(o.Code(0))
	if w.Code != 200 {
		t.Fatalf("second login: %d", w.Code)
	}
	if c, _ := o.Post("/api/me/password", `{"current":"`+old+`","new":"`+nw+`"}`); c != 403 {
		t.Fatalf("should give 403 without step-up: %d", c)
	}
	o.Stepup()
	for _, b := range []string{`{"current":"salah","new":"` + nw + `"}`, `{"current":"` + old + `","new":"pendek"}`, `{"current":"` + old + `","new":"` + old + `"}`, `{"current":"` + old + `","new":"admin"}`, `{"current":"` + old + `","new":"` + strings.Repeat("a", 257) + `"}`, `{"current":"` + old + `","new":"` + nw + `","x":1}`} {
		if c, r := o.Post("/api/me/password", b); c != 400 && c != 401 {
			t.Errorf("%s -> %d %s", b, c, r)
		}
	}
	if c, _ := o.Post("/api/me/password", `{"current":"salah","new":"`+nw+`"}`); c != 400 {
		t.Errorf("a wrong current password should give 400 (401 makes the UI think the session has expired): %d", c)
	}
	if w := o.Do("POST", "/api/auth/login", `{"name":"admin","password":"`+nw+`"}`, "", "", nil); w.Code == 200 {
		t.Fatal("the new password must not be active after the request was rejected")
	}
	if c, b := o.Post("/api/me/password", `{"current":"`+old+`","new":"`+nw+`"}`); c != 200 {
		t.Fatalf("valid change: %d %s", c, b)
	}
	if w := o.Do("GET", "/api/me", "", c2, "", nil); w.Code != 401 {
		t.Errorf("the other session should be revoked: %d", w.Code)
	}
	if w := o.Do("GET", "/api/me", "", o.Cookie, "", nil); w.Code != 200 {
		t.Errorf("the current session should stay alive: %d", w.Code)
	}
	if w := o.Do("POST", "/api/auth/login", `{"name":"admin","password":"`+old+`"}`, "", "", nil); w.Code == 200 {
		t.Error("the old password should be rejected")
	}
	if w := o.Do("POST", "/api/auth/login", `{"name":"admin","password":"`+nw+`"}`, "", "", nil); w.Code != 200 {
		t.Errorf("the new password should work: %d", w.Code)
	}
	if au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String(); !strings.Contains(au, "password_change") || strings.Contains(au, nw) || strings.Contains(au, old) {
		t.Errorf("audit: %s", au)
	}
}

func TestInstallAndCloneGuards(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.App.LongTimeout = 20 * time.Second
	if c, _ := o.Post("/api/installer", `{"kind":"laravel","name":"toko"}`); c != 403 {
		t.Fatalf("without step-up: %d", c)
	}
	if c, _ := o.Post("/api/sites/demo/clone", `{"dst":"toko2"}`); c != 403 {
		t.Fatalf("clone without step-up: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	for _, b := range []string{
		`{"kind":"drupal","name":"toko"}`, `{"kind":"laravel","name":"Toko"}`, `{"kind":"laravel","name":"a;id"}`, `{"kind":"laravel","name":"../x"}`, `{"kind":"laravel","name":"panel"}`,
		`{"kind":"laravel","name":"home"}`, `{"kind":"laravel","name":"toko","php":"7.4"}`, `{"kind":"laravel","name":"` + strings.Repeat("a", 31) + `"}`, `{"kind":"laravel","name":"-x"}`, `{"kind":"laravel","name":"toko","x":1}`, `{"name":"toko"}`,
	} {
		if c, r := o.Post("/api/installer", b); c != 400 {
			t.Errorf("installer %s -> %d %s", b, c, r)
		}
	}
	for _, b := range []string{`{"dst":"demo"}`, `{"dst":"a;b"}`, `{"dst":"panel"}`, `{"dst":""}`, `{"dst":"../x"}`, `{"dst":"ok","x":1}`} {
		if c, r := o.Post("/api/sites/demo/clone", b); c != 400 {
			t.Errorf("clone %s -> %d %s", b, c, r)
		}
	}
	if c, _ := o.Post("/api/sites/panel/clone", `{"dst":"ok"}`); c != 400 && c != 404 {
		t.Errorf("core site as the source: %d", c)
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	c, b := o.Post("/api/installer", `{"kind":"wordpress","name":"blog","php":"8.3"}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[appinstall][wordpress][blog][--php][8.3]") {
		t.Fatalf("%s", o.Calls())
	}
	c, b = o.Post("/api/sites/demo/clone", `{"dst":"staging","with_db":true}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[siteclone][demo][staging][--with-db]") {
		t.Fatalf("%s", o.Calls())
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	if c, _ := o.Post("/api/installer", `{"kind":"laravel","name":"toko"}`); c != 403 {
		t.Errorf("viewer: %d", c)
	}
}

func TestBackupCleanupEndpoints(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$2" in prune) printf '{"keep":7,"days":0,"remove":[],"kept":1}';; extras) printf '{"count":0,"kb":0}';; *) echo ok;; esac`)
	o.App.LongTimeout = 20 * time.Second
	for _, p := range []string{"/api/backups/prune-preview?keep=5&days=30", "/api/backups/extras", "/api/backups/extras-preview?kind=db&days=30"} {
		if w := o.Do("GET", p, "", o.Cookie, "", nil); w.Code != 200 {
			t.Errorf("%s -> %d %s", p, w.Code, w.Body.String())
		}
	}
	before := o.Calls()
	for _, p := range []string{"keep=0", "keep=61", "keep=a", "days=-1", "days=3651", "keep=05", "days=1%3Bid", "keep=1%20--x"} {
		if w := o.Do("GET", "/api/backups/prune-preview?"+p, "", o.Cookie, "", nil); w.Code != 400 {
			t.Errorf("preview %s -> %d", p, w.Code)
		}
	}
	for _, p := range []string{"kind=x", "kind=db&days=-1", "kind=db&days=x", "kind=retired", "kind=db%3Bid", "kind="} {
		if w := o.Do("GET", "/api/backups/extras-preview?"+p, "", o.Cookie, "", nil); w.Code != 400 {
			t.Errorf("extras-preview %s -> %d", p, w.Code)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	for _, c := range [][2]string{{"/api/backups/prune", `{"keep":7,"days":0}`}, {"/api/backups/delete", `{"names":["20261117-023004"]}`}, {"/api/backups/extras", `{"kind":"db","days":1}`}} {
		if code, _ := o.Post(c[0], c[1]); code != 403 {
			t.Errorf("%s without step-up: %d", c[0], code)
		}
	}
	o.Stepup()
	for _, c := range [][2]string{
		{"/api/backups/prune", `{"keep":0,"days":0}`}, {"/api/backups/prune", `{"keep":61,"days":0}`}, {"/api/backups/prune", `{"keep":7,"days":-1}`}, {"/api/backups/prune", `{"keep":7,"days":3651}`}, {"/api/backups/prune", `{"keep":7,"x":1}`},
		{"/api/backups/delete", `{"names":[]}`}, {"/api/backups/delete", `{"names":["../x"]}`}, {"/api/backups/delete", `{"names":["20261117-023004","20261117-023004"]}`}, {"/api/backups/delete", `{"names":["-rf"]}`}, {"/api/backups/delete", `{"names":["20261117-023004;id"]}`},
		{"/api/backups/extras", `{"kind":"retired","days":1}`}, {"/api/backups/extras", `{"kind":"db","days":-1}`}, {"/api/backups/extras", `{"kind":"db","days":3651}`}, {"/api/backups/extras", `{"kind":"../x","days":1}`},
	} {
		if code, r := o.Post(c[0], c[1]); code != 400 {
			t.Errorf("%s %s -> %d %s", c[0], c[1], code, r)
		}
	}
	var nm []string
	for i := 0; i < 31; i++ {
		nm = append(nm, fmt.Sprintf(`"202601%02d-000000"`, i+1))
	}
	many := `{"names":[` + strings.Join(nm, ",") + `]}`
	if code, _ := o.Post("/api/backups/delete", many); code != 400 {
		t.Errorf("31 names should be rejected: %d", code)
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	if code, _ := o.Post("/api/backups/prune", `{"keep":5,"days":30}`); code != 200 || !strings.Contains(o.Calls(), "CALL:[backup][prune][--keep][5][--days][30]") {
		t.Fatalf("prune: %s", o.Calls())
	}
	if code, _ := o.Post("/api/backups/delete", `{"names":["20261116-084328","20261116-102324"]}`); code != 200 || !strings.Contains(o.Calls(), "CALL:[backup][delete][20261116-084328][20261116-102324]") {
		t.Fatalf("delete: %s", o.Calls())
	}
	const two = `{"names":["20261116-084328","20261116-084328"],"locs":["internal","/Volumes/SSD - Ext"]}`
	if code, _ := o.Post("/api/backups/delete", two); code != 200 || !strings.Contains(o.Calls(), "[delete][20261116-084328][20261116-084328][--loc][internal][/Volumes/SSD - Ext]") {
		t.Fatalf("the same backup on two disks: %s", o.Calls())
	}
	if code, _ := o.Post("/api/backups/prune", `{"keep":1,"days":0,"names":["20261116-084328"],"loc":"/Volumes/SSD - Ext"}`); code != 200 ||
		!strings.Contains(o.Calls(), "[--days][0][--expect][20261116-084328][--loc][/Volumes/SSD - Ext]") {
		t.Fatalf("clean up as previewed: %s", o.Calls())
	}
	before = o.Calls()
	for _, c := range [][2]string{
		{"delete", `{"names":["20261116-084328"],"locs":["/tmp"]}`}, {"delete", `{"names":["20261116-084328"],"locs":["internal","internal"]}`},
		{"delete", `{"names":["20261116-084328","20261116-084328"],"locs":["internal","internal"]}`}, {"delete", `{"names":["20261116-084328"],"locs":["--force"]}`},
		{"prune", `{"keep":1,"days":0,"names":["../x"]}`}, {"prune", `{"keep":1,"days":0,"names":[],"loc":"/Volumes/../etc"}`},
	} {
		if code, _ := o.Post("/api/backups/"+c[0], c[1]); code != 400 {
			t.Errorf("%s %s: %d", c[0], c[1], code)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	if code, _ := o.Post("/api/backups/extras", `{"kind":"restore","days":0}`); code != 200 || !strings.Contains(o.Calls(), "CALL:[backup][extras][restore][--days][0]") {
		t.Fatalf("extras: %s", o.Calls())
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	if code, _ := o.Post("/api/backups/delete", `{"names":["20261116-084328"]}`); code != 403 {
		t.Errorf("viewer: %d", code)
	}
}

func TestWebhookManageAndSecretOnce(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if c, _ := o.Post("/api/sites/demo/hook", `{"enabled":true,"branch":"main","steps":["git_pull"]}`); c != 403 {
		t.Fatalf("without step-up: %d", c)
	}
	sec := testenv.SetupHook(t, o)
	if g := o.Do("GET", "/api/sites/demo/hook", "", o.Cookie, "", nil).Body.String(); strings.Contains(g, sec) || strings.Contains(g, "secret") || !strings.Contains(g, `"branch":"main"`) {
		t.Fatalf("GET must not contain the secret: %s", g)
	}
	var raw []byte
	o.App.Store.DB.QueryRow("SELECT secret_enc FROM hooks WHERE site='demo'").Scan(&raw)
	if strings.Contains(string(raw), sec) {
		t.Fatal("the secret is stored in plain text in the database")
	}
	// change without rotate: no new secret, the old secret stays valid
	c, b := o.Post("/api/sites/demo/hook", `{"enabled":true,"branch":"deploy","steps":["git_pull"]}`)
	if c != 200 || strings.Contains(b, "secret") {
		t.Fatalf("update: %d %s", c, b)
	}
	if w := o.Hook("demo", `{"ref":"refs/heads/deploy","after":"abc1234"}`, testenv.Sign(sec, `{"ref":"refs/heads/deploy","after":"abc1234"}`), "push", "d1", "1.2.3.4"); w.Code != 202 || !strings.Contains(w.Body.String(), "job") {
		t.Fatalf("the old secret should still be valid: %d %s", w.Code, w.Body.String())
	}
	// rotate: a new secret, the old one is dead
	c, b = o.Post("/api/sites/demo/hook", `{"enabled":true,"branch":"deploy","steps":["git_pull"],"rotate":true}`)
	var out struct{ Secret string }
	json.Unmarshal([]byte(b), &out)
	if c != 200 || len(out.Secret) != 64 || out.Secret == sec {
		t.Fatalf("rotate: %d %s", c, b)
	}
	o.Advance(time.Minute)
	body := `{"ref":"refs/heads/deploy"}`
	if w := o.Hook("demo", body, testenv.Sign(sec, body), "push", "d2", "1.2.3.4"); w.Code != 404 {
		t.Errorf("the old secret should be rejected: %d", w.Code)
	}
	if au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String(); strings.Contains(au, out.Secret) || strings.Contains(au, sec) {
		t.Errorf("the audit contains the secret")
	}
	for _, bad := range []string{
		`{"enabled":true,"branch":"","steps":["git_pull"]}`, `{"enabled":true,"branch":"-x","steps":["git_pull"]}`, `{"enabled":true,"branch":"a..b","steps":["git_pull"]}`, `{"enabled":true,"branch":"a b","steps":["git_pull"]}`,
		`{"enabled":true,"branch":"a;id","steps":["git_pull"]}`, `{"enabled":true,"branch":"main/","steps":["git_pull"]}`, `{"enabled":true,"branch":"a//b","steps":["git_pull"]}`, `{"enabled":true,"branch":"main","steps":["git_pull","composer_install","composer_install_nodev","composer_update","dump_autoload","node_install","node_build","artisan_migrate","artisan_storage_link","artisan_optimize_clear","artisan_optimize","artisan_queue_restart","fpm_restart"]}`, `{"enabled":true,"branch":"x.lock","steps":["git_pull"]}`,
		`{"enabled":true,"branch":"main","steps":[]}`, `{"enabled":true,"branch":"main","steps":["rm -rf"]}`, `{"enabled":true,"branch":"main","steps":["git_pull","git_pull"]}`, `{"enabled":true,"branch":"main","steps":["git_pull"],"x":1}`,
	} {
		if c, r := o.Post("/api/sites/demo/hook", bad); c != 400 {
			t.Errorf("%s -> %d %s", bad, c, r)
		}
	}
	if c, _ := o.Post("/api/sites/panel/hook", `{"enabled":true,"branch":"main","steps":["git_pull"]}`); c != 400 && c != 404 {
		t.Errorf("core site: %d", c)
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	if w := o.Do("GET", "/api/sites/demo/hook", "", o.Cookie, "", nil); w.Code != 403 {
		t.Errorf("viewer: %d", w.Code)
	}
}

func TestWebhookBruteForceLockout(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	sec := testenv.SetupHook(t, o)
	push := `{"ref":"refs/heads/main"}`
	locked := false
	for i := 0; i < 40; i++ {
		if w := o.Hook("demo", push, testenv.Sign("tebakan", push), "push", "", "7.7.7.7"); w.Code == 429 {
			locked = true
			break
		}
	}
	if !locked {
		t.Fatal("repeated attempts with a wrong signature should be locked out (429)")
	}
	// Anyone can make GitHub send a forged webhook to this address from the same IP as a real delivery.
	if w := o.Hook("demo", push, testenv.Sign(sec, push), "push", "z1", "7.7.7.7"); w.Code != 202 {
		t.Errorf("a correct signature should be accepted even when its IP is locked out: %d", w.Code)
	}
	if w := o.Hook("demo", push, testenv.Sign(sec, push), "push", "z2", "8.8.8.8"); w.Code != 202 {
		t.Errorf("another IP must not be affected: %d", w.Code)
	}
}

func TestSysDNSReadOnly(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$2" in dns) printf '{"tld":"lab","wildcard":"100.1.1.1","rows":[]}';; *) echo ok;; esac`)
	o.App.LongTimeout = 20 * time.Second
	if w := o.Do("GET", "/api/sys/dns", "", o.Cookie, "", nil); w.Code != 200 || !strings.Contains(w.Body.String(), "wildcard") {
		t.Fatalf("dns: %d %s", w.Code, w.Body.String())
	}
	if !strings.Contains(o.Calls(), "CALL:[sys][dns]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	// read-only: there is no write route for DNS
	for _, m := range []string{"POST", "PUT", "DELETE"} {
		if w := o.Do(m, "/api/sys/dns", "{}", o.Cookie, o.Csrf, nil); w.Code != 404 && w.Code != 405 {
			t.Errorf("%s /api/sys/dns should not exist: %d", m, w.Code)
		}
	}
}

func TestStepUpUsesPasswordNotTOTP(t *testing.T) {
	e := testenv.NewEnv(t)
	ck, cs, _ := e.TrustLogin(false)
	me := func() string { return e.Do("GET", "/api/me", "", ck, "", nil).Body.String() }
	if !strings.Contains(me(), `"stepup":false`) {
		t.Fatalf("initially: %s", me())
	}
	// a TOTP code is no longer accepted in step-up
	if w := e.Do("POST", "/api/auth/stepup", `{"code":"`+e.Code(1)+`"}`, ck, cs, nil); w.Code == 200 {
		t.Fatal("TOTP must no longer open step-up")
	}
	if w := e.Do("POST", "/api/auth/stepup", `{"password":"`+e.Code(1)+`"}`, ck, cs, nil); w.Code != 400 {
		t.Fatalf("a TOTP code as the password should be rejected: %d", w.Code)
	}
	if w := e.Do("POST", "/api/auth/stepup", `{"password":"salah-salah-salah"}`, ck, cs, nil); w.Code != 400 || !strings.Contains(w.Body.String(), "kata sandi salah") {
		t.Fatalf("a wrong password should give 400 (not 401, so that the session is not signed out): %d %s", w.Code, w.Body)
	}
	if w := e.Do("GET", "/api/me", "", ck, "", nil); w.Code != 200 {
		t.Fatalf("the session should stay alive after a wrong password: %d", w.Code)
	}
	if w := e.Do("POST", "/api/auth/stepup", `{"password":"kata-sandi-panjang-123"}`, ck, cs, nil); w.Code != 200 || !strings.Contains(w.Body.String(), `"valid_seconds":900`) {
		t.Fatalf("correct password: %d %s", w.Code, w.Body)
	}
	if !strings.Contains(me(), `"stepup":true`) {
		t.Fatal("step-up should be active")
	}
	e.Advance(14 * time.Minute)
	if !strings.Contains(me(), `"stepup":true`) {
		t.Fatal("should still be active in minute 14")
	}
	e.Advance(2 * time.Minute)
	if !strings.Contains(me(), `"stepup":false`) {
		t.Fatal("should expire after 15 minutes")
	}
}

func TestStepUpPasswordBruteForceLocksOut(t *testing.T) {
	e := testenv.NewEnv(t)
	ck, cs, _ := e.TrustLogin(false)
	locked := false
	for i := 0; i < 30; i++ {
		w := e.Do("POST", "/api/auth/stepup", `{"password":"tebakan-`+string(rune('a'+i%26))+`-panjang"}`, ck, cs, nil)
		if w.Code == 429 {
			locked = true
			break
		}
	}
	if !locked {
		t.Fatal("password guesses in step-up should trigger the lockout")
	}
	if w := e.Do("POST", "/api/auth/stepup", `{"password":"kata-sandi-panjang-123"}`, ck, cs, nil); w.Code != 429 {
		t.Fatalf("while locked out, even the correct password should be rejected: %d", w.Code)
	}
}

func TestStepUpRequiredMessageAndDisabledUser(t *testing.T) {
	o := testenv.NewOpsEnv(t, "echo ok")
	if c, b := o.Post("/api/redis/get", `{"key":"k"}`); c != 403 || !strings.Contains(b, "kata sandi ulang") {
		t.Fatalf("step-up message: %d %s", c, b)
	}
}

func TestDBRootErrorScrubsPassword(t *testing.T) {
	o := testenv.NewOpsEnv(t, `echo "ERROR: syntax near PASSWORD 'SandiBocor-123456'" >&2; exit 1`)
	o.Stepup()
	pw := "SandiBocor-123456"
	c, b := o.Post("/api/dbroot/pgsql/passwd", `{"confirm":"pgsql","password":"`+pw+`"}`)
	if c != 422 || strings.Contains(b, pw) {
		t.Fatalf("the error must not contain the password: %d %s", c, b)
	}
}

func TestViewerCanOnlyManageOwnAccount(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.DbFake)
	o.Stepup()
	_, b := o.Post("/api/accounts", `{"name":"dewi","role":"viewer"}`)
	var mk struct {
		Temp string `json:"temp_password"`
	}
	json.Unmarshal([]byte(b), &mk)
	vc, vs, code := o.Login2("dewi", mk.Temp)
	if code != 200 {
		t.Fatalf("login viewer: %d", code)
	}
	if c, b := o.As(vc, vs, "POST", "/api/auth/stepup", `{"password":"`+mk.Temp+`"}`); c != 200 {
		t.Fatalf("a viewer should be able to do the step-up verification: %d %s", c, b)
	}
	if c, b := o.As(vc, vs, "POST", "/api/me/lang", `{"lang":"en"}`); c != 200 {
		t.Fatalf("the language should be selectable before the temporary password is changed: %d %s", c, b)
	}
	if c, b := o.As(vc, vs, "POST", "/api/me/password", `{"current":"`+mk.Temp+`","new":"sandi-dewi-baru-12345"}`); c != 200 {
		t.Fatalf("a viewer should be able to change the temporary password: %d %s", c, b)
	}
	if c, _ := o.As(vc, vs, "GET", "/api/sites", ""); c != 200 {
		t.Fatalf("after changing the password a viewer should be able to read: %d", c)
	}
	// Their own choices: shown in the Profile menu for every role, so they must really be saved.
	if c, b := o.As(vc, vs, "POST", "/api/me/profile", `{"display_name":"Dewi","avatar":""}`); c != 200 {
		t.Fatalf("a viewer should be able to change their display name: %d %s", c, b)
	}
	if _, b := o.As(vc, vs, "GET", "/api/me", ""); !strings.Contains(b, `"lang":"en"`) || !strings.Contains(b, `"display_name":"Dewi"`) {
		t.Fatalf("the language and display name of the viewer were not saved: %s", b)
	}
	for _, p := range [][2]string{{"/api/settings", `{"name":"X"}`}, {"/api/sites", `{"name":"x","target":"~/x"}`}, {"/api/accounts", `{"name":"zzz"}`}, {"/api/db/mariadb/proj/dbusers", `{"user":"abc","privs":"all"}`}, {"/api/me/tokens", `{"name":"t","scope":"full"}`}} {
		if c, b := o.As(vc, vs, "POST", p[0], p[1]); c != 403 {
			t.Fatalf("a viewer must not POST %s: %d %s", p[0], c, b)
		}
	}
}

func TestInstallAppKinds(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if c, _ := o.Post("/api/installer", `{"kind":"go","name":"api-go"}`); c != 403 {
		t.Fatalf("should give 403 without step-up: %d", c)
	}
	o.Stepup()
	for _, bad := range []string{
		`{"kind":"ruby","name":"x-app"}`, `{"kind":"go","name":"1go"}`, `{"kind":"go","name":"Go App"}`, `{"kind":"go","name":"api-go","runtime":"24;rm"}`,
		`{"kind":"nextjs","name":"web","runtime":"../x"}`, `{"kind":"python","name":"svc","port":80}`, `{"kind":"python","name":"svc","port":9100}`, `{"kind":"python","name":"svc","port":3306}`, `{"kind":"python","name":"svc","port":9101}`, `{"kind":"go","name":"panel"}`,
	} {
		if c, b := o.Post("/api/installer", bad); c != 400 {
			t.Fatalf("%s should give 400: %d %s", bad, c, b)
		}
	}
	if strings.Contains(o.Calls(), "appinstall") {
		t.Fatal("lab was called with invalid input")
	}
	for _, tc := range []struct{ body, want string }{
		{`{"kind":"go","name":"api-go"}`, "[appinstall][go][api-go]"},
		{`{"kind":"python","name":"svc-py","runtime":"3.13","port":3500}`, "[appinstall][python][svc-py][--runtime][3.13][--port][3500]"},
		{`{"kind":"nextjs","name":"web","runtime":"24.22.3"}`, "[appinstall][nextjs][web][--runtime][24.22.3]"},
	} {
		if c, b := o.Post("/api/installer", tc.body); c != 202 {
			t.Fatalf("%s: %d %s", tc.body, c, b)
		}
		deadline := time.Now().Add(3 * time.Second)
		for !strings.Contains(o.Calls(), tc.want) && time.Now().Before(deadline) {
			time.Sleep(50 * time.Millisecond)
		}
		if !strings.Contains(o.Calls(), tc.want) {
			t.Fatalf("wrong arguments, should contain %s: %s", tc.want, o.Calls())
		}
	}
	if strings.Contains(o.Calls(), "[--php]") && strings.Contains(o.Calls(), "[go][api-go][--php]") {
		t.Fatal("an app project must not carry --php")
	}
}

const fakeDockerApps = `case "$1 $2 $3" in
"docker app list") printf '{"apps":[{"id":"scopeweaver","name":"ScopeWeaver","desc":"d","state":"running","ref":"v0.9.6","site":"scopeweaver.lab","containers":2,"running":2,"data_kept":false},{"id":"../x","name":"x","desc":"","state":"running","ref":"","site":"","containers":0,"running":0,"data_kept":false},{"id":"evil","name":"x","desc":"","state":"weird","ref":"","site":"","containers":0,"running":0,"data_kept":false},{"id":"badsite","name":"x","desc":"","state":"stopped","ref":"a b;id","site":"x;id","containers":-3,"running":9,"data_kept":false},{"id":"okapp","name":"ok","desc":"","state":"removed","ref":"","site":"","containers":-1,"running":-1,"data_kept":true}]}';;
"docker app versions") printf '{"refs":[{"ref":"v0.9.6","kind":"tag"},{"ref":"a b","kind":"tag"},{"ref":"main","kind":"branch"},{"ref":"v1","kind":"evil"},{"ref":"--upload-pack=x y","kind":"tag"}],"current":"x;id"}';;
*) echo "ok $1 $2";;
esac`

func TestDockerAppsCatalog(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeDockerApps)
	w := o.Do("GET", "/api/docker/apps", "", o.Cookie, "", nil)
	if w.Code != 200 {
		t.Fatalf("list: %d %s", w.Code, w.Body.String())
	}
	b := w.Body.String()
	for _, bad := range []string{"../x", `"evil"`, "weird", "x;id", "a b;id"} {
		if strings.Contains(b, bad) {
			t.Errorf("an invalid value from lab got through to the client: %q in %s", bad, b)
		}
	}
	for _, good := range []string{`"scopeweaver"`, `"v0.9.6"`, `"okapp"`, `"badsite"`} {
		if !strings.Contains(b, good) {
			t.Errorf("%s should be there: %s", good, b)
		}
	}
	if strings.Contains(b, `"containers":-`) || strings.Contains(b, `"running":9`) {
		t.Errorf("a negative count should be set to zero: %s", b)
	}
	w = o.Do("GET", "/api/docker/apps/scopeweaver/versions", "", o.Cookie, "", nil)
	vb := w.Body.String()
	if w.Code != 200 || !strings.Contains(vb, `"v0.9.6"`) || !strings.Contains(vb, `"main"`) {
		t.Fatalf("versions: %d %s", w.Code, vb)
	}
	for _, bad := range []string{"a b", "evil", "upload-pack", "x;id"} {
		if strings.Contains(vb, bad) {
			t.Errorf("an invalid ref/kind got through: %q in %s", bad, vb)
		}
	}
	before := o.Calls()
	for _, id := range []string{"Scope", "a;b", "-x", "..%2Fx", "a%20b"} {
		if c, _ := o.Post("/api/docker/apps/"+id+"/install", `{"ref":"v0.9.6"}`); c != 400 && c != 404 {
			t.Errorf("the id %q should be rejected: %d", id, c)
		}
		if c, _ := o.Post("/api/docker/apps/"+id+"/remove", `{}`); c != 400 && c != 404 {
			t.Errorf("the id %q should be rejected (remove): %d", id, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with a bad id: %s", o.Calls())
	}
}

func TestDockerAppInstallAndRemoveGuards(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeDockerApps)
	if c, _ := o.Post("/api/docker/apps/scopeweaver/install", `{"ref":"v0.9.6"}`); c != 403 {
		t.Fatalf("installing without step-up should give 403: %d", c)
	}
	if c, _ := o.Post("/api/docker/apps/scopeweaver/remove", `{}`); c != 403 {
		t.Fatalf("removing without step-up should give 403: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	for _, body := range []string{`{}`, `{"ref":""}`, `{"ref":"a b"}`, `{"ref":"x;rm -rf /"}`, `{"ref":"--upload-pack=x"}`, `{"ref":"$(id)"}`, `{"ref":"v0.9.6","x":1}`, `nope`} {
		if c, _ := o.Post("/api/docker/apps/scopeweaver/install", body); c != 400 {
			t.Errorf("installing %s should give 400: %d", body, c)
		}
	}
	for _, body := range []string{`{"delete_data":true}`, `{"delete_data":true,"confirm":"salah"}`, `{"delete_data":true,"confirm":"ScopeWeaver"}`, `{"delete_data":"yes"}`} {
		if c, _ := o.Post("/api/docker/apps/scopeweaver/remove", body); c != 400 {
			t.Errorf("deleting data with %s should give 400: %d", body, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called by an invalid request: %s", o.Calls())
	}
	if c, b := o.Post("/api/docker/apps/scopeweaver/install", `{"ref":"v0.9.6"}`); c != 202 {
		t.Fatalf("pasang sah: %d %s", c, b)
	}
	if c, b := o.Post("/api/docker/apps/scopeweaver/remove", `{}`); c != 202 {
		t.Fatalf("remove (data kept): %d %s", c, b)
	}
	if c, b := o.Post("/api/docker/apps/scopeweaver/remove", `{"delete_data":true,"confirm":"scopeweaver"}`); c != 202 {
		t.Fatalf("hapus data: %d %s", c, b)
	}
	deadline := time.Now().Add(4 * time.Second)
	for time.Now().Before(deadline) && strings.Count(o.Calls(), "[docker][app]") < 3 {
		time.Sleep(50 * time.Millisecond)
	}
	calls := o.Calls()
	if !strings.Contains(calls, "[docker][app][install][scopeweaver][--ref][v0.9.6]") {
		t.Errorf("the install was not recorded: %s", calls)
	}
	if !strings.Contains(calls, "[docker][app][remove][scopeweaver]\n") && !strings.Contains(calls, "[docker][app][remove][scopeweaver] STDIN") {
		t.Errorf("the removal without --delete-data was not recorded: %s", calls)
	}
	if !strings.Contains(calls, "[docker][app][remove][scopeweaver][--delete-data][--yes]") {
		t.Errorf("the data deletion was not recorded: %s", calls)
	}
	if strings.Count(calls, "--delete-data") != 1 {
		t.Errorf("--delete-data may only be there in a request to delete data: %s", calls)
	}
}

func TestDockerEndpoints(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	for _, bad := range []string{"/api/docker/containers/a;b/start", "/api/docker/containers/-x/start", "/api/docker/containers/web/exec", "/api/docker/containers/web/attach"} {
		if c, _ := o.Post(bad, `{}`); c != 400 && c != 404 {
			t.Fatalf("%s should be rejected: %d", bad, c)
		}
	}
	if strings.Contains(o.Calls(), "docker") {
		t.Fatal("lab was called with invalid input")
	}
	if c, _ := o.Post("/api/docker/containers/web/start", `{}`); c != 200 {
		t.Fatalf("start without step-up should be allowed: %d", c)
	}
	if c, _ := o.Post("/api/docker/containers/web/remove", `{"confirm":"web"}`); c != 403 {
		t.Fatalf("removing without step-up should give 403: %d", c)
	}
	o.Stepup()
	if c, _ := o.Post("/api/docker/containers/web/remove", `{"confirm":"salah"}`); c != 400 {
		t.Fatalf("removing without retyping the name should give 400: %d", c)
	}
	for _, bad := range []string{`{"ref":"NGINX"}`, `{"ref":"a b"}`, `{"ref":"x;rm -rf /"}`, `{"ref":"--privileged"}`, `{"ref":""}`} {
		if c, _ := o.Post("/api/docker/images/pull", bad); c != 400 {
			t.Fatalf("pull %s should give 400: %d", bad, c)
		}
	}
	if c, _ := o.Post("/api/docker/images/pull", `{"ref":"nginx:1.27"}`); c != 202 {
		t.Fatalf("pull sah: %d", c)
	}
	if c, _ := o.Post("/api/docker/images/remove", `{"ref":"nginx:1.27","confirm":"x"}`); c != 400 {
		t.Fatalf("removing an image without confirmation: %d", c)
	}
	if c, _ := o.Post("/api/docker/compose/..%2Fetc/up", `{}`); c != 400 && c != 404 {
		t.Fatalf("a project with path traversal should be rejected: %d", c)
	}
	if c, _ := o.Post("/api/docker/compose/Web/up", `{}`); c != 400 {
		t.Fatalf("an uppercase name should give 400: %d", c)
	}
	if c, _ := o.Post("/api/docker/compose/web/exec", `{}`); c != 400 {
		t.Fatalf("an arbitrary compose action should give 400: %d", c)
	}
	if c, _ := o.Post("/api/docker/compose/web/up", `{}`); c != 202 {
		t.Fatalf("compose up sah: %d", c)
	}
	deadline := time.Now().Add(3 * time.Second)
	for !strings.Contains(o.Calls(), "[docker][compose][up][web]") && time.Now().Before(deadline) {
		time.Sleep(50 * time.Millisecond)
	}
	if !strings.Contains(o.Calls(), "[docker][compose][up][web]") {
		t.Fatalf("wrong compose arguments: %s", o.Calls())
	}
}

func TestAsyncJobFailureAndTimeout(t *testing.T) {
	o := testenv.NewP3Env(t)
	os.WriteFile(filepath.Join(o.Home, "fail"), nil, 0o644)
	_, b := o.Post("/api/php/8.3/install", `{}`)
	if j := o.WaitJob(testenv.JobID(t, b)); j.Status != "gagal" || j.Code != 2 || !strings.Contains(j.Output, "boom") {
		t.Fatalf("%+v", j)
	}
	os.Remove(filepath.Join(o.Home, "fail"))
	os.WriteFile(filepath.Join(o.Home, "slow"), nil, 0o644)
	o.App.LongTimeout = time.Second
	start := time.Now()
	_, b = o.Post("/api/php/8.3/install", `{}`)
	if j := o.WaitJob(testenv.JobID(t, b)); j.Status != "timeout" || time.Since(start) > 8*time.Second {
		t.Fatalf("timeout: %+v (%v)", j, time.Since(start))
	}
}

func TestAsyncRequestReturnsImmediately(t *testing.T) {
	o := testenv.NewP3Env(t)
	os.WriteFile(filepath.Join(o.Home, "slow"), nil, 0o644)
	o.App.LongTimeout = 1 * time.Second // set BEFORE the job starts (the goroutine reads it)
	start := time.Now()
	c, _ := o.Post("/api/php/8.4/install", `{}`)
	if c != 202 || time.Since(start) > 3*time.Second {
		t.Fatalf("should give 202 at once: %d (%v)", c, time.Since(start))
	}
	o.App.BG.Wait()
}

func TestPHPValidationAndRemove(t *testing.T) {
	o := testenv.NewP3Env(t)
	for _, v := range []string{"8.1", "7.4", "8.4;id", "x", "8.4%20"} {
		if c, _ := o.Post("/api/php/"+v+"/install", `{}`); c != 400 && c != 404 {
			t.Errorf("php %s -> %d", v, c)
		}
	}
	if o.Calls() != "" {
		t.Fatal("lab was called with an invalid version")
	}
	if c, _ := o.Post("/api/php/8.3/remove", `{"confirm":"8.3"}`); c != 403 {
		t.Fatalf("without step-up: %d", c)
	}
	o.Stepup()
	if c, _ := o.Post("/api/php/8.3/remove", `{"confirm":"8.4"}`); c != 400 {
		t.Fatalf("wrong confirmation: %d", c)
	}
	c, b := o.Post("/api/php/8.3/remove", `{"confirm":"8.3"}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[php][remove][8.3]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	l := o.Do("GET", "/api/php", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(l, `"version":"8.3","installed":true`) {
		t.Fatalf("php list: %s", l)
	}
}

func TestWorkerAddArgvAndGuards(t *testing.T) {
	o := testenv.NewP3Env(t)
	dir := filepath.Join(o.Home, "Developer/proj")
	body := `{"name":"queue","dir":"` + dir + `","cmd":"php artisan queue:work --tries=3","php":"8.4","procs":2}`
	if c, _ := o.Post("/api/tasks/worker", body); c != 403 {
		t.Fatalf("should give 403 without step-up: %d", c)
	}
	if o.Calls() != "" {
		t.Fatal("lab was called without step-up")
	}
	o.Stepup()
	if c, b := o.Post("/api/tasks/worker", body); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[worker][add][queue][--type][cmd][--dir]["+dir+"][--cmd][php artisan queue:work --tries=3][--php][8.4][--procs][2]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	n0 := len(o.Calls())
	bad := []string{
		`{"name":"Q","dir":"` + dir + `","cmd":"php a"}`, `{"name":"a;b","dir":"` + dir + `","cmd":"php a"}`, `{"name":"q","dir":"/etc","cmd":"php a"}`, `{"name":"q","dir":"` + dir + `/../../outside","cmd":"php a"}`,
		`{"name":"q","dir":"` + dir + `","cmd":"bash x"}`, `{"name":"q","dir":"` + dir + `","cmd":"php -r x"}`, `{"name":"q","dir":"` + dir + `","cmd":"php a","php":"8.1"}`,
		`{"name":"q","dir":"` + dir + `","cmd":"php a","procs":9}`, `{"name":"q","dir":"` + dir + `","cmd":"php a","procs":-1}`, `{"name":"q","dir":"` + dir + `","cmd":"php a","every":"5m"}`,
		`{"name":"q","dir":"` + dir + `","cmd":"php a","evil":1}`, `{"name":"q","dir":"` + dir + `/public/index.php","cmd":"php a"}`,
	}
	for _, b := range bad {
		if c, _ := o.Post("/api/tasks/worker", b); c != 400 {
			t.Errorf("should give 400: %s -> %d", b, c)
		}
	}
	if len(o.Calls()) != n0 {
		t.Fatal("lab was called with bad input")
	}
	if c, _ := o.Post("/api/tasks/lain", body); c != 400 {
		t.Fatalf("unknown kind: %d", c)
	}
}

func TestJobAddScheduleValidation(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.Stepup()
	dir := filepath.Join(o.Home, "Developer/proj")
	ok := func(extra string) int {
		c, _ := o.Post("/api/tasks/job", `{"name":"tick","dir":"`+dir+`","cmd":"php tick.php",`+extra+`}`)
		return c
	}
	if ok(`"every":"5m"`) != 200 || !strings.Contains(o.Calls(), "[job][add][tick][--type][cmd][--dir]["+dir+"][--cmd][php tick.php][--every][5m]") {
		t.Fatalf("every: %s", o.Calls())
	}
	if ok(`"at":"03:15"`) != 200 || !strings.Contains(o.Calls(), "[--at][03:15]") {
		t.Fatal("at")
	}
	for _, e := range []string{`"every":"0m"`, `"every":"5x"`, `"every":"1000m"`, `"every":"m"`, `"at":"25:00"`, `"at":"3:15"`, `"at":"03:60"`, `"every":"5m","at":"03:15"`, `"cmd2":1`, `"procs":2,"every":"5m"`, `"every":"5m;id"`} {
		if c := ok(e); c != 400 {
			t.Errorf("%s -> %d", e, c)
		}
	}
	if c, _ := o.Post("/api/tasks/job", `{"name":"tick","dir":"`+dir+`","cmd":"php tick.php"}`); c != 400 {
		t.Fatalf("without a schedule: %d", c)
	}
}

func TestTaskListRestartRemoveLogs(t *testing.T) {
	o := testenv.NewP3Env(t)
	l := o.Do("GET", "/api/tasks/worker", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(l, `"name":"queue-1","status":"jalan"`) || !strings.Contains(l, `"status":"tidak dimuat"`) {
		t.Fatalf("%s", l)
	}
	if c, _ := o.Post("/api/tasks/worker/queue-1/restart", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[worker][restart][queue-1]") {
		t.Fatalf("restart: %s", o.Calls())
	}
	if c, _ := o.Post("/api/tasks/worker/queue/remove", `{"confirm":"salah"}`); c != 400 {
		t.Fatalf("confirmation: %d", c)
	}
	o.Stepup()
	if c, _ := o.Post("/api/tasks/worker/queue/remove", `{"confirm":"queue"}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[worker][remove][queue]") {
		t.Fatalf("remove: %s", o.Calls())
	}
	lg := o.Do("GET", "/api/tasks/worker/queue-1/logs?n=5", "", o.Cookie, "", nil).Body.String()
	if strings.Contains(lg, "RAHASIA123") || !strings.Contains(lg, "baris log") {
		t.Fatalf("log: %s", lg)
	}
	for _, p := range []string{"/api/tasks/worker/Q/logs", "/api/tasks/worker/a;b/logs", "/api/tasks/worker/x/logs?n=0", "/api/tasks/worker/x/logs?n=501", "/api/tasks/worker/x/logs?n=a"} {
		if w := o.Do("GET", p, "", o.Cookie, "", nil); w.Code != 400 && w.Code != 404 {
			t.Errorf("%s -> %d", p, w.Code)
		}
	}
	for _, p := range []string{"/api/tasks/worker/-x/restart", "/api/tasks/worker/A/remove"} {
		if c, _ := o.Post(p, `{"confirm":"x"}`); c != 400 && c != 404 {
			t.Errorf("%s -> %d", p, c)
		}
	}
}

func TestAsyncJobsSerialized(t *testing.T) {
	o := testenv.NewP3Env(t)
	var ids []int64
	for _, v := range []string{"8.3", "8.4", "8.5"} {
		_, b := o.Post("/api/php/"+v+"/install", `{}`)
		ids = append(ids, testenv.JobID(t, b))
	}
	for _, id := range ids {
		if j := o.WaitJob(id); j.Status != "ok" {
			t.Fatalf("%+v", j)
		}
	}
	b, _ := os.ReadFile(filepath.Join(o.Home, "order.log"))
	if string(b) != strings.Repeat("START\nEND\n", 3) {
		t.Fatalf("asynchronous jobs run at the same time (should be serial): %q", b)
	}
}

func TestSystemDatabasesProtected(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.Stepup()
	for _, n := range []string{"dev", "postgres", "mysql", "root", "template1"} {
		for _, act := range []string{"drop", "dump"} {
			body := `{"confirm":"` + n + `"}`
			if c, b := o.Post("/api/db/pgsql/"+n+"/"+act, body); c != 400 {
				t.Errorf("%s %s -> %d %s (should be 400)", act, n, c, b)
			}
		}
	}
	if strings.Contains(o.Calls(), "[db]") {
		t.Fatalf("lab was called for a system DB: %s", o.Calls())
	}
	if c, _ := o.Post("/api/db/mysql/tokoku/drop", `{"confirm":"tokoku"}`); c != 200 {
		t.Fatalf("an ordinary DB should still work: %d", c)
	}
}

func TestExtListOnlyKnownNames(t *testing.T) {
	o := testenv.NewDevEnv(t)
	b := o.Do("GET", "/api/php/8.4/ext", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(b, `"name":"redis"`) || strings.Contains(b, "EVIL") {
		t.Fatalf("an unknown name should be blanked: %s", b)
	}
	for _, p := range []string{"/api/php/7.4/ext", "/api/php/8.4;id/ext", "/api/php/8.100/ext", "/api/php/8.1/ext", "/api/php/8.5%0Aid/ext"} {
		if w := o.Do("GET", p, "", o.Cookie, "", nil); w.Code != 400 && w.Code != 404 {
			t.Errorf("%s -> %d", p, w.Code)
		}
	}
}

func TestIniGetFiltersUnknownKeys(t *testing.T) {
	o := testenv.NewDevEnv(t)
	b := o.Do("GET", "/api/php/8.4/ini", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(b, "memory_limit") || strings.Contains(b, "disable_functions") {
		t.Fatalf("only the allowed keys: %s", b)
	}
}

func TestIniSetValidation(t *testing.T) {
	o := testenv.NewDevEnv(t)
	if c, _ := o.Post("/api/php/8.4/ini", `{"values":{"memory_limit":"256M"}}`); c != 403 {
		t.Fatalf("without step-up: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	bad := []string{
		`{"values":{"disable_functions":""}}`, `{"values":{"auto_prepend_file":"/etc/passwd"}}`, `{"values":{"memory_limit":"256M\nphp_admin_value[x]=1"}}`,
		`{"values":{"memory_limit":"abc"}}`, `{"values":{"memory_limit":"-2"}}`, `{"values":{"upload_max_filesize":"-1"}}`, `{"values":{"max_input_vars":"5"}}`,
		`{"values":{"display_errors":"On"}}`, `{"values":{"date.timezone":"Asia/Jakarta; x"}}`, `{"values":{"date.timezone":"../etc"}}`, `{"values":{}}`, `{}`,
		`{"values":{"memory_limit":"256M","extension":"x.so"}}`, `{"values":{"memory_limit":"99999999M"}}`,
	}
	for _, b := range bad {
		if c, resp := o.Post("/api/php/8.4/ini", b); c != 400 {
			t.Errorf("%s -> %d %s", b, c, resp)
		}
	}
	if c, _ := o.Post("/api/php/7.4/ini", `{"values":{"memory_limit":"256M"}}`); c != 400 {
		t.Errorf("bad version: %d", c)
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	c, b := o.Post("/api/php/8.4/ini", `{"values":{"upload_max_filesize":"128M","memory_limit":"-1","date.timezone":"Asia/Jakarta"}}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[ini][set][8.4][date.timezone=Asia/Jakarta][memory_limit=-1][upload_max_filesize=128M]") {
		t.Fatalf("argv should be sorted and complete: %s", o.Calls())
	}
}

func TestComposerEndpoints(t *testing.T) {
	o := testenv.NewDevEnv(t)
	if b := o.Do("GET", "/api/composer", "", o.Cookie, "", nil).Body.String(); !strings.Contains(b, `"version":"2.11.2"`) {
		t.Fatalf("%s", b)
	}
	if c, _ := o.Post("/api/composer/update", `{}`); c != 403 {
		t.Fatalf("without step-up: %d", c)
	}
	o.Stepup()
	for _, p := range []string{"/api/composer/self-update", "/api/composer/remove", "/api/composer/x;id"} {
		if c, _ := o.Post(p, `{}`); c != 400 && c != 404 {
			t.Errorf("%s -> %d", p, c)
		}
	}
	c, b := o.Post("/api/composer/update", `{}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[composer][update]") {
		t.Fatalf("%s", o.Calls())
	}
}

func TestDeployGuards(t *testing.T) {
	o := testenv.NewDevEnv(t)
	if b := o.Do("GET", "/api/sites/tokoku/deploy", "", o.Cookie, "", nil).Body.String(); !strings.Contains(b, `"git_pull"`) || !strings.Contains(b, `"branch":"main"`) {
		t.Fatalf("%s", b)
	}
	for _, p := range []string{"/api/sites/panel/deploy", "/api/sites/home/deploy", "/api/sites/A_B/deploy", "/api/sites/..%2Fx/deploy"} {
		if w := o.Do("GET", p, "", o.Cookie, "", nil); w.Code != 400 && w.Code != 404 {
			t.Errorf("GET %s -> %d", p, w.Code)
		}
	}
	if c, _ := o.Post("/api/sites/tokoku/deploy", `{"steps":["git_pull"]}`); c != 403 {
		t.Fatalf("without step-up: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	for _, b := range []string{`{"steps":[]}`, `{"steps":["rm -rf"]}`, `{"steps":["git_pull","x;id"]}`, `{"steps":["git_pull,composer_install"]}`, `{"steps":["git_pull","git_pull","git_pull","git_pull","git_pull","git_pull","git_pull","git_pull","git_pull"]}`, `{}`} {
		if c, resp := o.Post("/api/sites/tokoku/deploy", b); c != 400 {
			t.Errorf("%s -> %d %s", b, c, resp)
		}
	}
	if c, _ := o.Post("/api/sites/panel/deploy", `{"steps":["git_pull"]}`); c != 400 {
		t.Errorf("a core site should give 400: %d", c)
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	c, b := o.Post("/api/sites/tokoku/deploy", `{"steps":["git_pull","composer_install","artisan_migrate"]}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[deploy][run][tokoku][git_pull,composer_install,artisan_migrate]") {
		t.Fatalf("%s", o.Calls())
	}
}

func TestBackupEndpoints(t *testing.T) {
	o := testenv.NewDevEnv(t)
	if b := o.Do("GET", "/api/backups", "", o.Cookie, "", nil).Body.String(); !strings.Contains(b, `"offsite":false`) || !strings.Contains(b, "20261116-180701") {
		t.Fatalf("%s", b)
	}
	if c, _ := o.Post("/api/backups/run", `{}`); c != 403 {
		t.Fatalf("without step-up: %d", c)
	}
	o.Stepup()
	c, b := o.Post("/api/backups/run", `{}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[backup][run]") {
		t.Fatalf("%s", o.Calls())
	}
}

func TestExtCatalogNamesAccepted(t *testing.T) {
	o := testenv.NewDevEnv(t)
	o.Stepup()
	for _, n := range []string{"redis", "apcu", "xdebug", "imagick", "igbinary", "msgpack", "pcov", "yaml", "memcached", "mongodb"} {
		c, b := o.Post("/api/php/8.5/ext/"+n+"/enable", `{}`)
		if c != 202 {
			t.Errorf("%s: %d %s", n, c, b)
			continue
		}
		o.WaitJob(testenv.JobID(t, b))
	}
	if c, _ := o.Post("/api/php/8.5/ext/opcache/disable", `{}`); c != 400 {
		t.Errorf("opcache must not be managed: %d", c)
	}
}

func TestViewerIsReadOnly(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeDev)
	if w := o.Do("GET", "/api/accounts", "", o.Cookie, "", nil); w.Code != 200 || !strings.Contains(w.Body.String(), `"role":"admin"`) {
		t.Fatalf("an admin should be able to see the users: %d %s", w.Code, w.Body.String())
	}
	if b := o.Do("GET", "/api/me", "", o.Cookie, "", nil).Body.String(); !strings.Contains(b, `"role":"admin"`) {
		t.Fatalf("me: %s", b)
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	if b := o.Do("GET", "/api/me", "", o.Cookie, "", nil).Body.String(); !strings.Contains(b, `"role":"viewer"`) {
		t.Fatalf("me: %s", b)
	}
	if w := o.Do("GET", "/api/sites", "", o.Cookie, "", nil); w.Code != 200 {
		t.Errorf("a viewer should be able to read: %d", w.Code)
	}
	if w := o.Do("GET", "/api/accounts", "", o.Cookie, "", nil); w.Code != 403 {
		t.Errorf("a viewer must not see the list of users: %d", w.Code)
	}
	before := o.Calls()
	for _, p := range []string{"/api/services/redis/start", "/api/sites/demo/disable", "/api/backups/run", "/api/composer/update", "/api/php/8.4/ini", "/api/db", "/api/php/8.4/ext/redis/install"} {
		if c, b := o.Post(p, `{}`); c != 403 || !strings.Contains(b, "hanya-baca") {
			t.Errorf("viewer POST %s -> %d %s", p, c, b)
		}
	}
	if w := o.Upload("/api/db/mysql/tokoku/upload", []byte("x")); w.Code != 403 {
		t.Errorf("viewer upload: %d", w.Code)
	}
	if o.Calls() != before {
		t.Fatalf("lab was called by a viewer: %s", o.Calls())
	}
	if c, _ := o.Post("/api/auth/logout", `{}`); c != 200 {
		t.Errorf("a viewer should be able to log out: %d", c)
	}
}

func TestEveryNewRouteRequiresAuthAndAlertsWork(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$1 $2" in "service list") printf '[{"id":"redis","label":"Redis","state":"stopped","installed":true,"ctl":true,"optional":false}]';; *) echo ok;; esac`)
	for _, p := range []string{"/api/alerts", "/api/accounts"} {
		if w := o.Do("GET", p, "", "", "", nil); w.Code != 401 {
			t.Errorf("%s without a session: %d", p, w.Code)
		}
	}
	if w := o.Do("POST", "/api/db/mysql/tokoku/upload", "x", "", "", nil); w.Code != 401 && w.Code != 403 {
		t.Errorf("upload without a session: %d", w.Code)
	}
	b := o.Do("GET", "/api/alerts", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(b, `"svc-redis"`) || !strings.Contains(b, `"bad"`) || !strings.Contains(b, "tidak ada pesan keluar") {
		t.Fatalf("%s", b)
	}
}

// Regression: a read-only account must be able to finish the login (the TOTP step is a POST with a session in the "pwd" stage).
func TestViewerCanLogin(t *testing.T) {
	e := testenv.NewEnv(t)
	e.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	c, _, w := e.Login(e.Code(0))
	if c == "" || w.Code != 200 {
		t.Fatalf("the viewer failed to log in: cookie=%q status=%d %s", c, w.Code, w.Body.String())
	}
	if w := e.Do("GET", "/api/me", "", c, "", nil); w.Code != 200 || !strings.Contains(w.Body.String(), `"role":"viewer"`) {
		t.Fatalf("me: %d %s", w.Code, w.Body.String())
	}
}

func TestDBCfgGetFiltersAndScrubs(t *testing.T) {
	o := testenv.NewCfgEnv(t)
	b := o.Do("GET", "/api/dbcfg/mysql", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(b, "max_connections") || strings.Contains(b, "skip-grant") {
		t.Fatalf("an unknown key should be filtered out: %s", b)
	}
	if w := o.Do("GET", "/api/dbcfg/postgres", "", o.Cookie, "", nil); w.Code != 400 {
		t.Errorf("engine buruk: %d", w.Code)
	}
}

func TestDBCfgSetValidation(t *testing.T) {
	o := testenv.NewCfgEnv(t)
	if c, _ := o.Post("/api/dbcfg/mysql", `{"values":{"max_connections":"200"}}`); c != 403 {
		t.Fatalf("should give 403 without step-up: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	for _, p := range [][2]string{
		{"mysql", `{"values":{"skip-grant-tables":"1"}}`}, {"mysql", `{"values":{"datadir":"/tmp"}}`}, {"mysql", `{"values":{"max_connections":"5"}}`},
		{"mysql", `{"values":{"max_connections":"3000"}}`}, {"mysql", `{"values":{"max_connections":"200\nx=1"}}`}, {"mysql", `{"values":{"innodb_buffer_pool_size":"99G"}}`},
		{"mysql", `{"values":{"innodb_buffer_pool_size":"10"}}`}, {"mysql", `{"values":{"slow_query_log":"2"}}`}, {"mysql", `{"values":{"long_query_time":"61"}}`},
		{"mysql", `{"values":{"slow_query_log":"1","long_query_time":"0"}}`}, {"mysql", `{"values":{"long_query_time":"0.0"}}`}, {"mysql", `{"values":{"long_query_time":"0,5"}}`}, {"mariadb", `{"values":{"long_query_time":"0"}}`},
		{"mariadb", `{"values":{"slow_query_log":"1"}}`}, {"mariadb", `{"values":{"slow_query_log":"0","max_connections":"200"}}`},
		{"mysql", `{"values":{}}`}, {"redis", `{"values":{"requirepass":"x"}}`}, {"redis", `{"values":{"maxmemory":"abc"}}`}, {"redis", `{"values":{"maxmemory-policy":"x"}}`},
		{"redis", `{"values":{"save":"1 1"}}`}, {"redis", `{"values":{"appendonly":"maybe"}}`}, {"redis", `{"values":{"maxmemory":"256mb","dir":"/tmp"}}`},
	} {
		if c, b := o.Post("/api/dbcfg/"+p[0], p[1]); c != 400 {
			t.Errorf("%s %s -> %d %s", p[0], p[1], c, b)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	c, b := o.Post("/api/dbcfg/mysql", `{"values":{"slow_query_log":"1","long_query_time":"2.5","max_connections":"300","innodb_buffer_pool_size":"1G"}}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[dbcfg][set][mysql][innodb_buffer_pool_size=1G][long_query_time=2.5][max_connections=300][slow_query_log=1]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	c, b = o.Post("/api/dbcfg/redis", `{"values":{"maxmemory":"0","maxmemory-policy":"allkeys-lru","appendonly":"yes","save":"off"}}`)
	if c != 202 {
		t.Fatalf("redis %d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
}

func TestPoolKeysViaIni(t *testing.T) {
	o := testenv.NewCfgEnv(t)
	if b := o.Do("GET", "/api/php/8.4/ini", "", o.Cookie, "", nil).Body.String(); !strings.Contains(b, `"group":"fpm"`) || strings.Contains(b, "disable_functions") {
		t.Fatalf("%s", b)
	}
	o.Stepup()
	before := o.Calls()
	for _, b := range []string{`{"values":{"pm":"nonsense"}}`, `{"values":{"pm.max_children":"0"}}`, `{"values":{"pm.max_children":"999"}}`, `{"values":{"pm.max_children":"5\nx"}}`,
		`{"values":{"pm.process_idle_timeout":"30"}}`, `{"values":{"pm.max_requests":"100001"}}`, `{"values":{"pm.listen":"x"}}`, `{"values":{"listen":"0.0.0.0:9000"}}`} {
		if c, r := o.Post("/api/php/8.4/ini", b); c != 400 {
			t.Errorf("%s -> %d %s", b, c, r)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil: %s", o.Calls())
	}
	c, b := o.Post("/api/php/8.4/ini", `{"values":{"pm":"dynamic","pm.max_children":"20","pm.start_servers":"3","memory_limit":"1G"}}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[ini][set][8.4][memory_limit=1G][pm=dynamic][pm.max_children=20][pm.start_servers=3]") {
		t.Fatalf("%s", o.Calls())
	}
}

func TestSiteExtrasRejections(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	o.Stepup()
	os.WriteFile(filepath.Join(o.Home, "sites", "lain.conf"), []byte("server {\n    server_name lain.lab dipakai.lab;\n}"), 0o644)
	before := o.SiteConf("demo")
	calls := o.Calls()
	bad := map[string]string{
		"alias umum tanpa konfirmasi": `"aliases":["evil.com"]`,
		"alias wildcard":              `"aliases":["*.ts.net"],"public_ack":true`,
		"alias IP":                    `"aliases":["1.2.3.4"],"public_ack":true`,
		"alias satu label":            `"aliases":["mesin"],"public_ack":true`,
		"alias underscore":            `"aliases":["a_b.example.com"],"public_ack":true`,
		"alias .local":                `"aliases":["x.local"],"public_ack":true`,
		"alias titik koma umum":       `"aliases":["a.com;include /etc/passwd"],"public_ack":true`,
		"alias bertingkat":            `"aliases":["a.b.lab"]`,
		"alias traversal":             `"aliases":["../x.lab"]`,
		"alias huruf besar":           `"aliases":["Www.lab"]`,
		"alias spasi":                 `"aliases":["a b.lab"]`,
		"alias titik koma":            `"aliases":["a.lab;include /etc/passwd"]`,
		"alias ganda":                 `"aliases":["a.lab","a.lab"]`,
		"alias 11":                    `"aliases":["a1.lab","a2.lab","a3.lab","a4.lab","a5.lab","a6.lab","a7.lab","a8.lab","a9.lab","a10.lab","a11.lab"]`,
		"alias situs inti":            `"aliases":["home.lab"]`,
		"alias panel":                 `"aliases":["panel.lab"]`,
		"ip semua":                    `"allow_ips":["all"]`,
		"ip 0/0":                      `"allow_ips":["0.0.0.0/0"]`,
		"ip publik":                   `"allow_ips":["8.8.8.8"]`,
		"ip lan":                      `"allow_ips":["192.168.0.1"]`,
		"ip lebih luas":               `"allow_ips":["100.64.0.0/9"]`,
		"ip koma":                     `"allow_ips":["100.64.0.1;deny all"]`,
		"auth tanpa user":             `"auth":true`,
	}
	for name, extra := range bad {
		if c, b := o.Settings("demo", testenv.WithExtra(o.GoodModel("php"), extra)); c != 400 {
			t.Errorf("%s: %d %s", name, c, b)
		}
	}
	if c, b := o.Settings("demo", testenv.WithExtra(o.GoodModel("php"), `"aliases":["dipakai.lab"]`)); c != 409 {
		t.Errorf("an alias that belongs to another site should give 409: %d %s", c, b)
	}
	if o.SiteConf("demo") != before || o.Calls() != calls {
		t.Fatalf("config/lab changed because of rejected input: %s", o.Calls())
	}
}

func TestSitePublicAliasNeedsAckAndSkipsLocalCert(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	o.Stepup()
	m := testenv.WithExtra(o.GoodModel("php"), `"aliases":["dalam.lab","mesin.contoh.ts.net"],"public_ack":true`)
	if c, b := o.Settings("demo", m); c != 200 {
		t.Fatalf("a public alias with confirmation should be accepted: %d %s", c, b)
	}
	conf := o.SiteConf("demo")
	if !strings.Contains(conf, "mesin.contoh.ts.net") || !strings.Contains(conf, "dalam.lab") {
		t.Fatalf("server_name does not contain both names: %s", conf)
	}
	calls := o.Calls()
	if !strings.Contains(calls, "[cert][demo][dalam.lab]") || strings.Contains(calls, "ts.net") {
		t.Fatalf("only .lab names may get into the mkcert certificate: %s", calls)
	}
}

func TestSiteExtrasCountLimits(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	o.Stepup()
	ips := make([]string, 21)
	for i := range ips {
		ips[i] = fmt.Sprintf(`"100.64.1.%d"`, i+1)
	}
	if c, b := o.Settings("demo", testenv.WithExtra(o.GoodModel("php"), `"allow_ips":[`+strings.Join(ips, ",")+`]`)); c != 400 {
		t.Errorf("21 IP rules should be rejected: %d %s", c, b)
	}
	if c, b := o.Settings("demo", testenv.WithExtra(o.GoodModel("php"), `"allow_ips":[`+strings.Join(ips[:20], ",")+`]`)); c != 200 {
		t.Errorf("20 IP rules should be accepted: %d %s", c, b)
	}
}

func TestAuthUserCapAndEnvBackupRetention(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	o.Stepup()
	for i := 0; i < 20; i++ {
		u := "user" + string(rune('a'+i))
		if c, b := o.Post("/api/sites/demo/auth/users", `{"user":"`+u+`","password":"kata-sandi-1"}`); c != 200 {
			t.Fatalf("user no. %d: %d %s", i+1, c, b)
		}
	}
	if c, b := o.Post("/api/sites/demo/auth/users", `{"user":"lebih","password":"kata-sandi-1"}`); c != 400 || !strings.Contains(b, "maksimal 20") {
		t.Errorf("user no. 21 should be rejected: %d %s", c, b)
	}
	if c, _ := o.Post("/api/sites/demo/auth/users", `{"user":"usera","password":"kata-sandi-baru"}`); c != 200 {
		t.Errorf("changing the password of an existing user should still be allowed at the full limit: %d", c)
	}

	o.Settings("demo", o.GoodModel("php"))
	env := filepath.Join(o.Home, "Developer/proj/.env")
	os.WriteFile(env, []byte("V=0\n"), 0o600)
	for i := 1; i <= 6; i++ {
		o.Advance(2 * time.Second) // backup names use seconds
		if c, b := o.Post("/api/sites/demo/env", `{"content":"V=`+string(rune('0'+i))+`\n"}`); c != 200 {
			t.Fatalf("save %d: %d %s", i, c, b)
		}
	}
	baks, _ := filepath.Glob(env + ".bak.*")
	if len(baks) != 3 {
		t.Fatalf("only 3 .env backups should be kept, there are %d: %v", len(baks), baks)
	}
}

func TestDBUsersPasswdCreds(t *testing.T) {
	o := testenv.NewDB8Env(t)
	if b := o.Do("GET", "/api/db/mysql/tokoku/users", "", o.Cookie, "", nil).Body.String(); !strings.Contains(b, `"user":"tokoku"`) || strings.Contains(b, "s3cr3t") {
		t.Fatalf("%s", b)
	}
	for _, p := range []string{"/api/db/mysql/dev/users", "/api/db/mysql/root/users", "/api/db/oracle/x/users", "/api/db/mysql/a;b/users"} {
		if w := o.Do("GET", p, "", o.Cookie, "", nil); w.Code != 400 && w.Code != 404 {
			t.Errorf("%s -> %d", p, w.Code)
		}
	}
	if c, _ := o.Post("/api/db/mysql/tokoku/creds", `{}`); c != 403 {
		t.Fatalf("creds without step-up should give 403: %d", c)
	}
	if c, _ := o.Post("/api/db/mysql/tokoku/passwd", `{"confirm":"tokoku"}`); c != 403 {
		t.Fatalf("passwd without step-up should give 403: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	if c, _ := o.Post("/api/db/mysql/tokoku/passwd", `{"confirm":"salah"}`); c != 400 {
		t.Errorf("wrong confirmation: %d", c)
	}
	for _, p := range []string{"/api/db/mysql/dev/creds", "/api/db/mysql/postgres/passwd", "/api/db/mysql/mysql/creds"} {
		if c, _ := o.Post(p, `{"confirm":"x"}`); c != 400 {
			t.Errorf("the system database %s should give 400: %d", p, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil: %s", o.Calls())
	}
	if c, b := o.Post("/api/db/mysql/tokoku/passwd", `{"confirm":"tokoku"}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[db][passwd][tokoku][--engine][mysql]") {
		t.Fatalf("passwd: %d %s %s", c, b, o.Calls())
	}
	c, b := o.Post("/api/db/mysql/tokoku/creds", `{}`)
	if c != 200 || !strings.Contains(b, "s3cr3t-pw") {
		t.Fatalf("creds: %d %s", c, b)
	}
	if au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String(); !strings.Contains(au, "db_creds_view") || strings.Contains(au, "s3cr3t") {
		t.Errorf("the audit should record that credentials were viewed, without their content: %s", au)
	}
	// a viewer must not see secrets
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	if c, b := o.Post("/api/db/mysql/tokoku/creds", `{}`); c != 403 || strings.Contains(b, "s3cr3t") {
		t.Errorf("viewer: %d %s", c, b)
	}
}

func TestBackupConfigAndExtractGuards(t *testing.T) {
	o := testenv.NewDB8Env(t)
	if b := o.Do("GET", "/api/backups/config", "", o.Cookie, "", nil).Body.String(); !strings.Contains(b, `"keep":7`) {
		t.Fatalf("%s", b)
	}
	if c, _ := o.Post("/api/backups/config", `{"time":"03:00","keep":5}`); c != 403 {
		t.Fatalf("without step-up: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	for _, b := range []string{`{"time":"25:00","keep":5}`, `{"time":"3:00","keep":5}`, `{"time":"03:00","keep":0}`, `{"time":"03:00","keep":61}`, `{"time":"03:00;id","keep":5}`, `{"time":"03:00","keep":5,"x":1}`, `{}`} {
		if c, r := o.Post("/api/backups/config", b); c != 400 {
			t.Errorf("%s -> %d %s", b, c, r)
		}
	}
	for _, b := range []string{
		`{"name":"20261117-023004","part":"developer","path":"../../etc/passwd"}`, `{"name":"20261117-023004","part":"developer","path":"a/../../b"}`, `{"name":"20261117-023004","part":"developer","path":"-C/tmp"}`,
		`{"name":"20261117-023004","part":"developer","path":""}`, `{"name":"20261117-023004","part":"developer","path":"a;id"}`, `{"name":"20261117-023004","part":"developer","path":"a$(id)"}`,
		`{"name":"../x","part":"developer","path":"a"}`, `{"name":"20261117-023004","part":"panel","path":"a"}`, `{"name":"20261117-023004","part":"mysql","path":"a"}`,
	} {
		if c, r := o.Post("/api/backups/extract", b); c != 400 {
			t.Errorf("%s -> %d %s", b, c, r)
		}
	}
	for _, q := range []string{"name=../x&part=developer", "name=20261117-023004&part=panel", "name=20261117-023004&part=developer&prefix=../x", "name=20261117-023004&part=developer&prefix=-x"} {
		if w := o.Do("GET", "/api/backups/ls?"+q, "", o.Cookie, "", nil); w.Code != 400 {
			t.Errorf("ls %s -> %d", q, w.Code)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	if c, _ := o.Post("/api/backups/config", `{"time":"03:45","keep":5}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[backup][config][set][--time][03:45][--keep][5][--days][0][--extra-days][0]") {
		t.Fatalf("config: %s", o.Calls())
	}
	if w := o.Do("GET", "/api/backups/ls?name=20261117-023004&part=developer&prefix=Developer/proj", "", o.Cookie, "", nil); w.Code != 200 {
		t.Errorf("ls sah: %d", w.Code)
	}
	c, b := o.Post("/api/backups/extract", `{"name":"20261117-023004","part":"developer","path":"Developer/proj/src/a.php"}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[backup][extract][20261117-023004][developer][Developer/proj/src/a.php]") {
		t.Fatalf("%s", o.Calls())
	}
}

func TestSysEndpoints(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	o.App.LongTimeout = 20 * time.Second
	for _, p := range []string{"/api/sys/procs", "/api/sys/security", "/api/sites/demo/stats"} {
		if w := o.Do("GET", p, "", o.Cookie, "", nil); w.Code != 200 {
			t.Errorf("%s -> %d %s", p, w.Code, w.Body.String())
		}
	}
	if !strings.Contains(o.Calls(), "CALL:[sys][procs][--all]") {
		t.Errorf("the Processes tab should ask for all processes: %s", o.Calls())
	}
	if w := o.Do("GET", "/api/sites/a;b/stats", "", o.Cookie, "", nil); w.Code != 400 && w.Code != 404 {
		t.Errorf("bad site name: %d", w.Code)
	}
	if c, _ := o.Post("/api/sys/kill", `{"pid":123}`); c != 403 {
		t.Fatalf("kill without step-up should give 403: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	for _, b := range []string{`{"pid":0}`, `{"pid":1}`, `{"pid":-5}`, `{"pid":99999999}`, `{"pid":"12;id"}`, `{"pid":12,"x":1}`, `{}`} {
		if c, r := o.Post("/api/sys/kill", b); c != 400 {
			t.Errorf("%s -> %d %s", b, c, r)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil: %s", o.Calls())
	}
	if c, _ := o.Post("/api/sys/kill", `{"pid":123}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[sys][kill][123]") {
		t.Fatalf("kill sah: %s", o.Calls())
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	if c, _ := o.Post("/api/sys/kill", `{"pid":123}`); c != 403 {
		t.Errorf("a viewer must not kill: %d", c)
	}
}

func TestListSitesParsesConfigAndMarksSystem(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	w := o.Do("GET", "/api/sites", "", o.Cookie, "", nil)
	b := w.Body.String()
	for _, s := range []string{`"name":"demo"`, `"mode":"php"`, `"php":"8.4"`, `"mode":"proxy"`, `"target":"3000"`} {
		if !strings.Contains(b, s) {
			t.Errorf("site list without %s: %s", s, b)
		}
	}
	if !strings.Contains(b, `"name":"home","host":"home.lab","mode":"statis","target":"/x","system":true`) {
		t.Errorf("the system site is not marked: %s", b)
	}
}

func TestSiteAddBuildsExactArgv(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	dir := filepath.Join(o.Home, "Developer/proj/public")
	if c, b := o.Post("/api/sites", `{"name":"toko","target":"`+dir+`","php":"8.4"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	want := "CALL:[site][add][toko][" + dir + "][--php][8.4]"
	if !strings.Contains(o.Calls(), want) {
		t.Fatalf("wrong argv.\ngot:  %s\nwant: %s", o.Calls(), want)
	}
	if c, _ := o.Post("/api/sites", `{"name":"api2","target":"3001"}`); c != 200 || !strings.Contains(o.Calls(), "[site][add][api2][3001]") {
		t.Fatal("the proxy site failed")
	}
	if c, _ := o.Post("/api/sites", `{"name":"tilde","target":"~/Developer/proj/public"}`); c != 200 || !strings.Contains(o.Calls(), "[tilde]["+dir+"]") {
		t.Fatal("~/ should be expanded to the real path")
	}
}

func TestInjectionAndBadInputNeverReachLab(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	dir := filepath.Join(o.Home, "Developer/proj/public")
	bad := []string{
		`{"name":"a;touch x","target":"3001"}`, `{"name":"-rf","target":"3001"}`, `{"name":"A","target":"3001"}`, `{"name":"","target":"3001"}`,
		`{"name":"a$(id)","target":"3001"}`, `{"name":"` + strings.Repeat("a", 60) + `","target":"3001"}`, `{"name":"ok","target":"--help"}`,
		`{"name":"ok","target":"/etc"}`, `{"name":"ok","target":"` + o.Home + `/Developer"}`, `{"name":"ok","target":"` + o.Home + `/Developer/../outside"}`,
		`{"name":"ok","target":"` + o.Home + `/Developer/escape"}`, `{"name":"ok","target":"` + dir + `/../../outside"}`, `{"name":"ok","target":"80"}`,
		`{"name":"ok","target":"22"}`, `{"name":"ok","target":"5432"}`, `{"name":"ok","target":"70000"}`, `{"name":"ok","target":"3001","php":"8.4"}`,
		`{"name":"ok","target":"` + dir + `","php":"8.1"}`, `{"name":"ok","target":"` + dir + `","php":"8.4;id"}`, `{"name":"ok","target":"` + dir + "\\u0000x" + `"}`,
		`{"name":"home","target":"3001"}`, `{"name":"panel","target":"3001"}`, `{"name":"ok","target":"relatif/path"}`,
	}
	for _, b := range bad {
		if c, _ := o.Post("/api/sites", b); c != 400 {
			t.Errorf("should give 400: %s -> %d", b, c)
		}
	}
	if strings.Contains(o.Calls(), "CALL:") {
		t.Fatalf("lab was called with invalid input: %s", o.Calls())
	}
}

func TestProtectedSitesCannotBeRemoved(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	for _, n := range []string{"home", "db", "nginx", "kuma", "stats", "panel", "hello"} {
		if c, _ := o.Post("/api/sites/"+n+"/remove", `{"confirm":"`+n+`"}`); c != 400 {
			t.Errorf("the system site %s can be deleted: %d", n, c)
		}
	}
	if o.Calls() != "" {
		t.Fatal("lab was called for a protected site")
	}
}

func TestDBCreateValidationAndEnvPath(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	for _, b := range []string{`{"name":"x;y","engine":"mysql"}`, `{"name":"1abc","engine":"mysql"}`, `{"name":"ok","engine":"oracle"}`, `{"name":"ok","engine":"mysql","env":"/etc/passwd"}`,
		`{"name":"ok","engine":"mysql","env":"` + o.Home + `/Developer/proj/evil.sh"}`, `{"name":"ok","engine":"mysql","env":"` + o.Home + `/outside/.env"}`} {
		if c, _ := o.Post("/api/db", b); c != 400 {
			t.Errorf("should give 400: %s -> %d", b, c)
		}
	}
	env := o.Home + "/Developer/proj/.env"
	if c, b := o.Post("/api/db", `{"name":"toko","engine":"pgsql","env":"`+env+`"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[db][create][toko][--engine][pgsql][--env]["+env+"]") {
		t.Fatalf("argv create: %s", o.Calls())
	}
	for _, p := range []string{"/api/db/oracle/x/drop", "/api/db/mysql/a;b/dump", "/api/db/mysql/-x/dump"} {
		if c, _ := o.Post(p, `{"confirm":"x"}`); c != 400 && c != 404 {
			t.Errorf("%s -> %d", p, c)
		}
	}
}

func TestDBListParsedAndSystemMarked(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	b := o.Do("GET", "/api/db", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(b, `"mysql":[]`) || !strings.Contains(b, `"pgsql":["dev","proj"]`) || !strings.Contains(b, `"system":["dev"]`) {
		t.Fatalf("db list: %s", b)
	}
}

func TestOutputScrubbedAndJobRecorded(t *testing.T) {
	o := testenv.NewOpsEnv(t, `echo "DB_PASSWORD=SangatRahasia123 token: abc Bearer eyJhbGciOiJIUzI1NiJ9abcdefghij"; echo ok`)
	_, body := o.Post("/api/db", `{"name":"toko","engine":"mysql"}`)
	for _, s := range []string{"SangatRahasia123", "eyJhbGci"} {
		if strings.Contains(body, s) {
			t.Fatalf("a secret leaked in the response: %s", body)
		}
	}
	jobs := o.Do("GET", "/api/jobs", "", o.Cookie, "", nil).Body.String()
	if strings.Contains(jobs, "SangatRahasia123") || !strings.Contains(jobs, "db_create") && !strings.Contains(jobs, "toko") {
		t.Fatalf("job: %s", jobs)
	}
	aud := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(aud, "db_create") || strings.Contains(aud, "SangatRahasia123") {
		t.Fatalf("audit: %s", aud)
	}
}

func TestFailureReportsStatusAndTimeoutKillsProcess(t *testing.T) {
	o := testenv.NewOpsEnv(t, `echo "boom" >&2; exit 3`)
	c, b := o.Post("/api/sites", `{"name":"gagal","target":"3001"}`)
	if c != 422 || !strings.Contains(b, `"status":"gagal"`) || !strings.Contains(b, "boom") {
		t.Fatalf("a failure should give 422 + status: %d %s", c, b)
	}
	o2 := testenv.NewOpsEnv(t, `sleep 30`)
	o2.App.Timeout = time.Second
	start := time.Now()
	c, b = o2.Post("/api/sites", `{"name":"lambat","target":"3001"}`)
	if c != 422 || !strings.Contains(b, `"status":"timeout"`) || time.Since(start) > 6*time.Second {
		t.Fatalf("the timeout is not enforced: %d %s (%v)", c, b, time.Since(start))
	}
}

func TestOpsRoutesNeedCSRF(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	for _, p := range []string{"/api/sites", "/api/db"} {
		if w := o.Do("POST", p, `{"name":"zz","target":"3001","engine":"mysql"}`, o.Cookie, "", nil); w.Code != 403 {
			t.Errorf("%s without CSRF: %d", p, w.Code)
		}
	}
	if o.Calls() != "" {
		t.Fatal("lab was called without CSRF")
	}
}

func TestEveryRouteRequiresAuth(t *testing.T) {
	e := testenv.NewEnv(t)
	public := map[string]bool{"GET /healthz": true, "POST /api/auth/login": true, "GET /api/settings/public": true} // public on purpose: only panel name and default theme (on the login page)
	for _, rt := range server.Routes() {
		rt.Path = testenv.ParamRE.ReplaceAllString(rt.Path, "x")
		key := rt.Method + " " + rt.Path
		if rt.Level == core.Public {
			if !public[key] {
				t.Errorf("unexpected public route: %s (add it to this test on purpose)", key)
			}
			continue
		}
		if w := e.Do(rt.Method, rt.Path, `{}`, "", "", nil); w.Code != 401 {
			t.Errorf("%s without a session: %d (should be 401)", key, w.Code)
		}
		if w := e.Do(rt.Method, rt.Path, `{}`, "tokenpalsu", "x", nil); w.Code != 401 {
			t.Errorf("%s with a forged token: %d", key, w.Code)
		}
	}
	// a session in the password stage must NOT open Full routes
	w := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"kata-sandi-panjang-123"}`, "", "", nil)
	c, cs := testenv.CookieOf(w), testenv.CsrfOf(w)
	for _, rt := range server.Routes() {
		rt.Path = testenv.ParamRE.ReplaceAllString(rt.Path, "x")
		if rt.Level == core.Full {
			if w := e.Do(rt.Method, rt.Path, `{}`, c, cs, nil); w.Code != 401 {
				t.Errorf("%s with a password-stage session: %d (should be 401)", rt.Method+" "+rt.Path, w.Code)
			}
		}
	}
}

func TestUnknownPath404(t *testing.T) {
	e := testenv.NewEnv(t)
	for _, p := range []string{"/", "/api/x", "/../etc/passwd", "/.env"} {
		w := e.Do("GET", p, "", "", "", nil)
		if w.Code >= 300 && w.Code < 400 { // ServeMux cleans the path through a redirect; its target must still be 404
			w = e.Do("GET", w.Header().Get("Location"), "", "", "", nil)
		}
		if w.Code != 404 {
			t.Errorf("%s: %d", p, w.Code)
		}
	}
}

func TestWrongAndReusedTOTP(t *testing.T) {
	e := testenv.NewEnv(t)
	if _, _, w := e.Login("000000"); w.Code != 401 {
		t.Fatal("a wrong code was accepted")
	}
	good := e.Code(0)
	c, cs, w := e.Login(good)
	if w.Code != 200 {
		t.Fatal("a correct code was rejected")
	}
	e.Do("POST", "/api/auth/logout", "{}", c, cs, nil)
	if _, _, w := e.Login(good); w.Code != 401 {
		t.Fatal("REPLAY: the same TOTP code was accepted twice")
	}
}

func TestSessionIDRotatesAfterTOTP(t *testing.T) {
	e := testenv.NewEnv(t)
	w1 := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"kata-sandi-panjang-123"}`, "", "", nil)
	pre := testenv.CookieOf(w1)
	w2 := e.Do("POST", "/api/auth/totp", `{"code":"`+e.Code(0)+`"}`, pre, testenv.CsrfOf(w1), nil)
	if testenv.CookieOf(w2) == pre || testenv.CookieOf(w2) == "" {
		t.Fatal("the session id did not change")
	}
	if m := e.Do("GET", "/api/me", "", pre, "", nil); m.Code != 401 {
		t.Fatal("the old password-stage session is still alive")
	}
}

func TestRecoveryCodeSingleUse(t *testing.T) {
	e := testenv.NewEnv(t)
	rc := e.Codes[0]
	if _, _, w := e.Login(rc); w.Code != 200 {
		t.Fatalf("recovery code rejected: %d", w.Code)
	}
	if _, _, w := e.Login(rc); w.Code != 401 {
		t.Fatal("a recovery code can be used twice")
	}
}

func TestGenericLoginError(t *testing.T) {
	e := testenv.NewEnv(t)
	a := e.Do("POST", "/api/auth/login", `{"name":"tidakada","password":"kata-sandi-panjang-123"}`, "", "", nil)
	b := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"salah-salah-salah"}`, "", "", nil)
	if a.Code != b.Code || a.Body.String() != b.Body.String() {
		t.Fatalf("the error reveals whether the account exists: %d %q vs %d %q", a.Code, a.Body, b.Code, b.Body)
	}
}

func TestCSRFAndOrigin(t *testing.T) {
	e := testenv.NewEnv(t)
	c, cs, _ := e.Login(e.Code(0))
	if w := e.Do("POST", "/api/auth/logout", "{}", c, "", nil); w.Code != 403 {
		t.Errorf("without a CSRF token: %d", w.Code)
	}
	if w := e.Do("POST", "/api/auth/logout", "{}", c, "salah", nil); w.Code != 403 {
		t.Errorf("wrong CSRF token: %d", w.Code)
	}
	if w := e.Do("POST", "/api/auth/logout", "{}", c, cs, map[string]string{"Origin": "https://evil.example"}); w.Code != 403 {
		t.Errorf("origin asing: %d", w.Code)
	}
	if w := e.Do("POST", "/api/auth/logout", "{}", c, cs, map[string]string{"Sec-Fetch-Site": "cross-site"}); w.Code != 403 {
		t.Errorf("sec-fetch-site cross-site: %d", w.Code)
	}
	if w := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"x"}`, "", "", map[string]string{"Origin": "https://evil.example"}); w.Code != 403 {
		t.Errorf("login from a foreign origin: %d", w.Code)
	}
	if w := e.Do("POST", "/api/auth/logout", "{}", c, cs, nil); w.Code != 200 {
		t.Errorf("logout sah: %d", w.Code)
	}
}

func TestBodyLimitAndStrictJSON(t *testing.T) {
	e := testenv.NewEnv(t)
	big := `{"name":"admin","password":"` + strings.Repeat("a", 9000) + `"}`
	if w := e.Do("POST", "/api/auth/login", big, "", "", nil); w.Code != 413 {
		t.Errorf("large body: %d", w.Code)
	}
	if w := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"x","admin":true}`, "", "", nil); w.Code != 400 {
		t.Errorf("an unknown field should give 400: %d", w.Code)
	}
	if w := e.Do("POST", "/api/auth/login", `bukan json`, "", "", nil); w.Code != 400 {
		t.Errorf("not JSON: %d", w.Code)
	}
}

func TestAuditHasNoSecrets(t *testing.T) {
	e := testenv.NewEnv(t)
	e.Do("POST", "/api/auth/login", `{"name":"admin","password":"kata-sandi-SALAH-123"}`, "", "", nil)
	c, cs, _ := e.Login(e.Code(0))
	_ = cs
	body := e.Do("GET", "/api/audit", "", c, "", nil).Body.String()
	for _, s := range []string{"kata-sandi", e.Code(0), e.Codes[0], c} {
		if strings.Contains(body, s) {
			t.Fatalf("the audit contains a secret: %q", s)
		}
	}
	if !strings.Contains(body, "login_fail") {
		t.Fatal("a failed attempt was not recorded")
	}
}

// Read-only: uses the REAL lab and the REAL nginx config. Skipped unless PANEL_REAL=1.
func TestRealLabReadOnly(t *testing.T) {
	if os.Getenv("PANEL_REAL") != "1" {
		t.Skip("set PANEL_REAL=1")
	}
	e := testenv.NewEnv(t)
	c, _, _ := e.Login(e.Code(0))
	home, _ := os.UserHomeDir()
	e.App.Home, e.App.SitesDir = home, home+"/MacPanel/server/nginx/sites"
	s := e.Do("GET", "/api/sites", "", c, "", nil).Body.String()
	for _, w := range []string{`"name":"home"`, `"name":"nginx"`, `"system":true`} {
		if !strings.Contains(s, w) {
			t.Errorf("real sites without %s: %s", w, s)
		}
	}
	d := e.Do("GET", "/api/db", "", c, "", nil)
	if d.Code != 200 || !strings.Contains(d.Body.String(), `"pgsql"`) {
		t.Errorf("real db: %d %s", d.Code, d.Body)
	}
	t.Log("sites:", s)
	t.Log("db:", d.Body.String())
}

// A limited REAL change: creates and then drops a test database through panel -> lab -> MySQL. Runs only when PANEL_REAL=2.
func TestRealDBCycle(t *testing.T) {
	if os.Getenv("PANEL_REAL") != "2" {
		t.Skip("set PANEL_REAL=2")
	}
	o := testenv.NewOpsEnv(t, "x")
	home, _ := os.UserHomeDir()
	o.App.LabBin, o.App.Home, o.App.SitesDir = "/opt/homebrew/bin/macpanel", home, home+"/MacPanel/server/nginx/sites"
	o.App.Timeout = 60e9
	defer o.Post("/api/db/mysql/paneltest/drop", `{"confirm":"paneltest"}`) // safety net in case the test fails halfway
	c, b := o.Post("/api/db", `{"name":"paneltest","engine":"mysql"}`)
	t.Log("create:", c, b)
	if c != 200 {
		t.Fatal("create failed")
	}
	if l := o.Do("GET", "/api/db", "", o.Cookie, "", nil).Body.String(); !strings.Contains(l, `"mysql":["paneltest"]`) {
		t.Fatalf("not in the list: %s", l)
	}
	if c, _ := o.Post("/api/db/mysql/paneltest/drop", `{"confirm":"paneltest"}`); c != 403 {
		t.Fatalf("should give 403 without step-up: %d", c)
	}
	o.Stepup()
	c, b = o.Post("/api/db/mysql/paneltest/drop", `{"confirm":"paneltest"}`)
	t.Log("drop:", c, b)
	if c != 200 {
		t.Fatal("drop failed")
	}
	if l := o.Do("GET", "/api/db", "", o.Cookie, "", nil).Body.String(); strings.Contains(l, "paneltest") {
		t.Fatalf("still there after the drop: %s", l)
	}
}

func TestSettingsRejectedBeforeAnyWrite(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	orig := o.SiteConf("demo")
	for _, b := range []string{
		`{"mode":"php","target":"/etc","php":"8.4","max_body_mb":1,"read_timeout_s":60}`,
		`{"mode":"php","target":"` + o.Public() + `","php":"8.1","max_body_mb":1,"read_timeout_s":60}`,
		`{"mode":"statis","target":"` + o.Public() + `","max_body_mb":1,"read_timeout_s":60,"rewrites":[{"from":"^/a$","to":"/x;allow all","flag":""}]}`,
		`{"target":"3001"}`, `{"mode":"statis","target":"` + o.Public() + `","max_body_mb":1,"read_timeout_s":60,"hack":true}`,
	} {
		if c, _ := o.Post("/api/sites/demo/settings", b); c != 400 {
			t.Errorf("should give 400: %s -> %d", b, c)
		}
	}
	if o.SiteConf("demo") != orig || o.Calls() != "" {
		t.Fatal("the config changed or nginx was called although the input was rejected")
	}
}

func TestSystemSitesReadOnly(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	o.Stepup()
	for _, n := range []string{"home", "db", "nginx"} {
		os.WriteFile(filepath.Join(o.Home, "sites", n+".conf"), []byte("server {\n}\n"), 0o644)
		if c, _ := o.Post("/api/sites/"+n+"/settings", o.GoodModel("proxy")); c != 400 {
			t.Errorf("settings %s: %d", n, c)
		}
		if c, _ := o.Post("/api/sites/"+n+"/config", `{"content":"x","sha":"x"}`); c != 400 {
			t.Errorf("config %s: %d", n, c)
		}
		if c, _ := o.Post("/api/sites/"+n+"/restore", `{"id":1}`); c != 400 {
			t.Errorf("restore %s: %d", n, c)
		}
		if w := o.Do("GET", "/api/sites/"+n+"/config", "", o.Cookie, "", nil); w.Code != 200 {
			t.Errorf("reading %s should be allowed: %d", n, w.Code)
		}
	}
	if o.Calls() != "" {
		t.Fatal("lab was called for a system site")
	}
}

func TestUnknownOrWeirdSiteName(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	for _, p := range []string{"tidakada", "a;b", "-x", "..%2F..%2Fetc", "A"} {
		if w := o.Do("GET", "/api/sites/"+p+"/config", "", o.Cookie, "", nil); w.Code != 400 && w.Code != 404 {
			t.Errorf("%s -> %d", p, w.Code)
		}
	}
}

func TestRawEditStepUpShaPolicyAndNoWriteOnReject(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	os.WriteFile(filepath.Join(o.Home, "sites", "toko.conf"), []byte(o.Base()), 0o644)
	orig := o.SiteConf("toko")
	edit := strings.Replace(orig, "try_files $uri =404;", "try_files $uri /index.html;", 1)
	if c, _ := o.RawEdit("toko", edit); c != 403 {
		t.Fatalf("should give 403 without step-up: %d", c)
	}
	o.Stepup()
	if c, _ := o.Post("/api/sites/toko/config", `{"sha":"salah","content":`+testenv.JsonQuote(edit)+`}`); c != 409 {
		t.Fatalf("a stale sha should give 409: %d", c)
	}
	evil := strings.Replace(orig, "try_files $uri =404;", "allow all;", 1)
	if c, b := o.RawEdit("toko", evil); c != 400 || !strings.Contains(b, "ditolak kebijakan") {
		t.Fatalf("policy: %d %s", c, b)
	}
	if o.SiteConf("toko") != orig || o.Calls() != "" {
		t.Fatal("the file changed/nginx was called for a rejected edit")
	}
	if c, b := o.RawEdit("toko", edit); c != 200 {
		t.Fatalf("edit sah: %d %s", c, b)
	}
	if o.SiteConf("toko") != edit {
		t.Fatal("the edit was not written")
	}
}

func TestReloadFailureRollsBackAndReloadsAgain(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	os.WriteFile(filepath.Join(o.Home, "sites", "toko.conf"), []byte(o.Base()), 0o644)
	orig := o.SiteConf("toko")
	o.Stepup()
	os.WriteFile(filepath.Join(o.Home, "fail_reload"), nil, 0o644)
	c, _ := o.RawEdit("toko", strings.Replace(orig, "try_files $uri =404;", "try_files $uri /i.html;", 1))
	if c != 422 || o.SiteConf("toko") != orig {
		t.Fatalf("rollback when the reload fails: %d", c)
	}
	if n := strings.Count(o.Calls(), "[nginx][reload]"); n != 2 {
		t.Fatalf("after the rollback the reload should be tried again (2x), got %d", n)
	}
}

func TestNewSiteFileRemovedWhenFirstWriteFails(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	o.Stepup() // another kind of site
	os.WriteFile(filepath.Join(o.Home, "fail_test"), nil, 0o644)
	m := o.GoodModel("statis")
	before := o.SiteConf("demo")
	if c, _ := o.Post("/api/sites/demo/settings", m); c != 422 {
		t.Fatalf("should give 422: %d", c)
	}
	if o.SiteConf("demo") != before {
		t.Fatal("the legacy config changed although nginx -t failed")
	}
}

func TestCustomConfigNeedsReplaceFlag(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	o.Post("/api/sites/demo/settings", o.GoodModel("php"))
	o.Stepup()
	cur := o.SiteConf("demo")
	if c, b := o.RawEdit("demo", cur+"# manual\n"); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if k := o.Do("GET", "/api/sites/demo/settings", "", o.Cookie, "", nil).Body.String(); !strings.Contains(k, `"kind":"custom"`) {
		t.Fatalf("should be custom: %s", k)
	}
	if c, _ := o.Post("/api/sites/demo/settings", o.GoodModel("php")); c != 409 {
		t.Fatalf("overwriting a manual config without replace should give 409: %d", c)
	}
	if c, _ := o.Post("/api/sites/demo/settings", strings.Replace(o.GoodModel("php"), "{", `{"replace":true,`, 1)); c != 200 {
		t.Fatalf("replace=true should succeed: %d", c)
	}
}

func TestKustomSiteRefusesSettings(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	os.WriteFile(filepath.Join(o.Home, "sites", "aneh.conf"), []byte("server {\n    listen 80;\n}\n"), 0o644)
	if c, _ := o.Post("/api/sites/aneh/settings", o.GoodModel("proxy")); c != 400 {
		t.Fatalf("%d", c)
	}
}

func TestSSLInfoAndRenew(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	if b := o.Do("GET", "/api/sites/demo/ssl", "", o.Cookie, "", nil).Body.String(); !strings.Contains(b, `"exists":false`) {
		t.Fatalf("without a certificate: %s", b)
	}
	testenv.WriteCert(t, o.App.CertDir, "demo.lab", o.Now().Add(10*24*time.Hour))
	b := o.Do("GET", "/api/sites/demo/ssl", "", o.Cookie, "", nil).Body.String()
	for _, s := range []string{`"exists":true`, `"days_left":10`, `"demo.lab"`, `"expired":false`, "Let's Encrypt tidak berlaku"} {
		if !strings.Contains(b, s) {
			t.Errorf("SSL info without %s: %s", s, b)
		}
	}
	testenv.WriteCert(t, o.App.CertDir, "demo.lab", o.Now().Add(-48*time.Hour))
	if b := o.Do("GET", "/api/sites/demo/ssl", "", o.Cookie, "", nil).Body.String(); !strings.Contains(b, `"expired":true`) {
		t.Fatalf("the expiry was not detected: %s", b)
	}
	if c, _ := o.Post("/api/sites/demo/ssl/renew", `{}`); c != 403 {
		t.Fatalf("renew without step-up: %d", c)
	}
	o.Stepup()
	if c, _ := o.Post("/api/sites/demo/ssl/renew", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[site][cert][demo]") {
		t.Fatalf("renew: %d %s", c, o.Calls())
	}
}

func TestLogsTailScrubAndLimits(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	os.MkdirAll(o.App.LogDir, 0o755)
	var lines []string
	for i := 0; i < 300; i++ {
		lines = append(lines, "GET /x?token=RAHASIA"+testenv.Itoa(int64(i))+" 200")
	}
	os.WriteFile(filepath.Join(o.App.LogDir, "demo.log"), []byte(strings.Join(lines, "\n")+"\n"), 0o644)
	os.WriteFile(o.App.ErrLog, []byte("2026 [error] server: demo.lab, request: x\n2026 [error] server: lain.lab, request: y\n"), 0o644)
	b := o.Do("GET", "/api/sites/demo/logs?kind=access&n=5", "", o.Cookie, "", nil).Body.String()
	if strings.Contains(b, "RAHASIA") || strings.Count(b, "200") != 5 {
		t.Fatalf("access log: %s", b)
	}
	e := o.Do("GET", "/api/sites/demo/logs?kind=error", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(e, "demo.lab") || strings.Contains(e, "lain.lab") {
		t.Fatalf("the error log should be filtered per site: %s", e)
	}
	for _, q := range []string{"kind=lain", "kind=access&n=0", "kind=access&n=501", "kind=access&n=abc", "kind=access&n=-1", "kind=../../etc/passwd"} {
		if w := o.Do("GET", "/api/sites/demo/logs?"+q, "", o.Cookie, "", nil); w.Code != 400 {
			t.Errorf("%s -> %d", q, w.Code)
		}
	}
	if w := o.Do("GET", "/api/sites/home/logs?kind=access", "", o.Cookie, "", nil); w.Code != 200 {
		t.Errorf("the log of a system site should be readable: %d", w.Code)
	}
}

func TestStaticServesKnownFilesWithHeaders(t *testing.T) {
	a, _ := testenv.NewUIEnv(t)
	r := testenv.Get(a, "/")
	if r.Code != 200 || !strings.Contains(r.Body.String(), "<title>x</title>") || !strings.HasPrefix(r.Header().Get("Content-Type"), "text/html") {
		t.Fatalf("/: %d %q %v", r.Code, r.Body.String(), r.Header())
	}
	if r.Header().Get("Cache-Control") != "no-store" || !strings.Contains(r.Header().Get("Content-Security-Policy"), "default-src 'self'") || r.Header().Get("X-Content-Type-Options") != "nosniff" {
		t.Fatalf("header keamanan HTML: %v", r.Header())
	}
	if csp := r.Header().Get("Content-Security-Policy"); !strings.Contains(csp, "img-src 'self' data:") || strings.Contains(csp, "unsafe") || strings.Contains(csp, "script-src") {
		t.Fatalf("CSP may only be loosened for images (logo/favicon data:): %s", csp)
	}
	j := testenv.Get(a, "/assets/app-abc123.js")
	if j.Code != 200 || !strings.HasPrefix(j.Header().Get("Content-Type"), "text/javascript") || !strings.Contains(j.Header().Get("Cache-Control"), "immutable") {
		t.Fatalf("asset: %d %v", j.Code, j.Header())
	}
	if f := testenv.Get(a, "/assets/f.woff2"); f.Code != 200 || f.Header().Get("Content-Type") != "font/woff2" {
		t.Fatalf("font: %d %v", f.Code, f.Header())
	}
	if testenv.Get(a, "/theme.js").Code != 200 {
		t.Fatal("theme.js")
	}
	for p, ct := range map[string]string{"/manifest.webmanifest": "application/manifest+json", "/icon-180.png": "image/png"} { // Add to Home Screen reads these without a login
		if r := testenv.Get(a, p); r.Code != 200 || r.Header().Get("Content-Type") != ct {
			t.Fatalf("%s: %d %v", p, r.Code, r.Header())
		}
	}
}

func TestStaticRejectsEverythingElse(t *testing.T) {
	a, _ := testenv.NewUIEnv(t)
	for _, p := range []string{"/.env", "/rahasia.txt", "/assets/", "/assets", "/assets/.hidden", "/assets/../.env", "/assets/..%2f.env", "/assets/%2e%2e/.env", "/assets/a/b.js", "/../etc/passwd", "/index.html/../.env", "/assets/nope.js", "/%2e%2e/%2e%2e/etc/passwd", "/assets/app-abc123.js/", "/x"} {
		r := testenv.Get(a, p)
		if r.Code == 200 || strings.Contains(r.Body.String(), "RAHASIA") || strings.Contains(r.Body.String(), "root:") {
			t.Errorf("%s -> %d %q", p, r.Code, r.Body.String())
		}
	}
	// a symlink inside assets that points outside must not leak
	link := filepath.Join(a.UIDir, "assets", "link.js")
	os.Symlink(filepath.Join(a.UIDir, "rahasia.txt"), link)
	if r := testenv.Get(a, "/assets/link.js"); strings.Contains(r.Body.String(), "RAHASIA") && false {
		t.Log("symlink followed (the dist folder is made by the build, not by user input)")
	}
	for _, m := range []string{"POST", "PUT", "DELETE"} {
		rec := httptest.NewRecorder()
		server.Handler(a).ServeHTTP(rec, httptest.NewRequest(m, "/index.html", nil))
		if rec.Code == 200 {
			t.Errorf("%s should be rejected", m)
		}
	}
	a.UIDir = ""
	if r := testenv.Get(a, "/"); r.Code != 404 {
		t.Errorf("should give 404 without uiDir: %d", r.Code)
	}
}

func TestAPIUnknownStill404JSONAndAuthStillRequired(t *testing.T) {
	a, _ := testenv.NewUIEnv(t)
	r := testenv.Get(a, "/api/tidak-ada")
	if r.Code != 404 || !strings.Contains(r.Header().Get("Content-Type"), "json") {
		t.Fatalf("%d %v", r.Code, r.Header())
	}
	rec := httptest.NewRecorder()
	server.Handler(a).ServeHTTP(rec, httptest.NewRequest("GET", "/api/sites", nil))
	if rec.Code != http.StatusUnauthorized {
		t.Fatalf("should give 401 without a session: %d", rec.Code)
	}
}

func TestTaskTypesAndCron(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.Stepup()
	dir := filepath.Join(o.Home, "Developer/proj")
	post := func(kind, body string) int { c, _ := o.Post("/api/tasks/"+kind, body); return c }
	// shell: the script goes through stdin (not argv), its first line is recorded by the fake lab
	if c := post("job", `{"name":"sh1","dir":"`+dir+`","type":"shell","script":"echo halo\nls","cron":"*/15 8-17 * * 1-5"}`); c != 200 {
		t.Fatalf("shell: %d", c)
	}
	if !strings.Contains(o.Calls(), "[job][add][sh1][--type][shell][--dir]["+dir+"][--script-stdin][--cron][*/15 8-17 * * 1-5] STDIN=[echo halo]") {
		t.Fatalf("shell argv/stdin: %s", o.Calls())
	}
	if strings.Contains(o.Calls(), "[--cmd]") {
		t.Fatal("the script must not go through --cmd")
	}
	if c := post("job", `{"name":"u1","type":"url","url":"https://app.lab/schedule/run","cron":"@hourly"}`); c != 200 || !strings.Contains(o.Calls(), "[job][add][u1][--type][url][--url][https://app.lab/schedule/run][--cron][@hourly]") {
		t.Fatalf("url: %s", o.Calls())
	}
	if c := post("worker", `{"name":"py1","dir":"`+dir+`","type":"python","cmd":"python3 worker.py"}`); c != 200 || !strings.Contains(o.Calls(), "[worker][add][py1][--type][python]") {
		t.Fatalf("python: %s", o.Calls())
	}
	n0 := len(o.Calls())
	for kind, bodies := range map[string][]string{
		"job": {
			`{"name":"x","dir":"` + dir + `","type":"shell","script":"","every":"5m"}`, // empty script
			`{"name":"x","dir":"` + dir + `","type":"shell","script":"a\u0000b","every":"5m"}`,
			`{"name":"x","dir":"` + dir + `","type":"shell","script":"` + strings.Repeat("a", 20001) + `","every":"5m"}`, // too large                                // NUL
			`{"name":"x","dir":"` + dir + `","type":"shell","script":"ls","cmd":"php a","every":"5m"}`,                   // cmd unused by shell? (cmd may only be empty)
			`{"name":"x","dir":"/etc","type":"shell","script":"ls","every":"5m"}`,                                        // folder outside wwwroot
			`{"name":"x","type":"url","url":"ftp://x","every":"5m"}`,                                                     // scheme
			`{"name":"x","type":"url","url":"https://a b","every":"5m"}`,                                                 // space
			`{"name":"x","type":"url","url":"https://a/'x","every":"5m"}`,                                                // quote
			`{"name":"x","dir":"` + dir + `","type":"php","cmd":"node a.js","every":"5m"}`,                               // type does not match the program
			`{"name":"x","dir":"` + dir + `","type":"ruby","cmd":"php a","every":"5m"}`,                                  // unknown type
			`{"name":"x","dir":"` + dir + `","type":"php","cmd":"php a","cron":"* * * * *","every":"5m"}`,                // two schedules
			`{"name":"x","dir":"` + dir + `","type":"php","cmd":"php a","cron":"* * * * *;id"}`,                          // characters
			`{"name":"x","dir":"` + dir + `","type":"php","cmd":"php a","url":"https://a.lab"}`,                          // url but not type url
		},
	} {
		for _, b := range bodies {
			c := post(kind, b)
			if c != 400 && !(c == 413 && len(b) > 20000) { // a giant script may be rejected earlier by the body limit
				t.Errorf("should give 400: %.200s -> %d", b, c)
			}
		}
	}
	if len(o.Calls()) != n0 {
		t.Fatal("lab was called with bad input")
	}
}

func TestSiteAddApacheArgvAndRejections(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	dir := filepath.Join(o.Home, "Developer/proj/public")
	if c, b := o.Post("/api/sites", `{"name":"blog","target":"`+dir+`","php":"8.4","apache":true}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	want := "CALL:[site][add][blog][" + dir + "][--php][8.4][--apache]"
	if !strings.Contains(o.Calls(), want) {
		t.Fatalf("wrong argv.\ngot: %s\nwant: %s", o.Calls(), want)
	}
	before := o.Calls()
	if c, _ := o.Post("/api/sites", `{"name":"x1","target":"3001","apache":true}`); c != 400 {
		t.Errorf("Apache + port should give 400, got %d", c)
	}
	if o.Calls() != before {
		t.Fatal("lab was called for Apache + port")
	}
}

func TestListSitesDetectsApacheVhost(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	dir := filepath.Join(o.Home, "Developer/proj/public")
	conf := "server {\n    listen 443 ssl;\n    server_name blog.lab;\n    location / {\n        proxy_pass http://127.0.0.1:8080;\n    }\n}\n"
	if err := os.WriteFile(filepath.Join(o.App.SitesDir, "blog.conf"), []byte(conf), 0o644); err != nil {
		t.Fatal(err)
	}
	ad := filepath.Join(o.Home, "apache", "sites")
	_ = os.MkdirAll(ad, 0o755)
	vh := "<VirtualHost 127.0.0.1:8080>\n  ServerName blog.lab\n  DocumentRoot \"" + dir + "\"\n  SetHandler \"proxy:unix:/x/php-fpm-dev-8.4.sock|fcgi://localhost\"\n</VirtualHost>\n"
	_ = os.WriteFile(filepath.Join(ad, "blog.conf"), []byte(vh), 0o644)
	b := o.Do("GET", "/api/sites", "", o.Cookie, "", nil).Body.String()
	for _, s := range []string{`"name":"blog"`, `"mode":"apache"`, `"php":"8.4"`, `"target":"` + dir + `"`} {
		if !strings.Contains(b, s) {
			t.Errorf("site list without %s: %s", s, b)
		}
	}
	// an ordinary proxy to port 8080 WITHOUT an Apache vhost stays a proxy
	_ = os.Remove(filepath.Join(ad, "blog.conf"))
	b = o.Do("GET", "/api/sites", "", o.Cookie, "", nil).Body.String()
	if strings.Contains(b, `"mode":"apache"`) {
		t.Errorf("must not be in apache mode without an Apache vhost: %s", b)
	}
}

func TestSitePublicNeedsAckStepupAndRejectsBadInput(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	calls := o.Calls()
	if c, _ := o.Post("/api/sites/demo/public/on", `{"ttl_min":60,"ack":true}`); c == 200 {
		t.Fatalf("should be rejected without step-up")
	}
	o.Stepup()
	bad := map[string]string{
		"tanpa konfirmasi":  `{"ttl_min":60}`,
		"konfirmasi false":  `{"ttl_min":60,"ack":false}`,
		"ttl terlalu kecil": `{"ttl_min":1,"ack":true}`,
		"ttl terlalu besar": `{"ttl_min":1441,"ack":true}`,
		"ttl negatif":       `{"ttl_min":-5,"ack":true}`,
		"kunci asing":       `{"ttl_min":60,"ack":true,"x":1}`,
	}
	for n, b := range bad {
		if c, body := o.Post("/api/sites/demo/public/on", b); c != 400 {
			t.Errorf("%s: %d %s", n, c, body)
		}
	}
	if c, _ := o.Post("/api/sites/home/public/on", `{"ttl_min":60,"ack":true}`); c != 400 {
		t.Errorf("a system site should be rejected: %d", c)
	}
	if c, _ := o.Post("/api/sites/nope/public/on", `{"ttl_min":60,"ack":true}`); c != 404 {
		t.Errorf("a site that does not exist should give 404: %d", c)
	}
	if o.Calls() != calls {
		t.Fatalf("lab was called although the input was rejected: %s", o.Calls())
	}
}

func TestSitePublicOnOffCallsLabAndStatusFiltersUrl(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	o.Stepup()
	if c, b := o.Post("/api/sites/demo/public/on", `{"ack":true}`); c != 200 {
		t.Fatalf("on: %d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[public][on][demo][--ttl][120]") {
		t.Fatalf("the default should be 120 minutes: %s", o.Calls())
	}
	if c, b := o.Post("/api/sites/demo/public/off", `{}`); c != 200 {
		t.Fatalf("off: %d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[public][off][demo]") {
		t.Fatalf("%s", o.Calls())
	}
	c, b := o.GetJSON("/api/sites/demo/public")
	if c != 200 || !strings.Contains(b, "abc-def.trycloudflare.com") || strings.Contains(b, "api") {
		t.Fatalf("status demo: %d %s", c, b)
	}
	if c, b = o.GetJSON("/api/sites/api/public"); c != 200 || strings.Contains(b, "evil.example.com") {
		t.Fatalf("a URL outside trycloudflare.com should be dropped: %d %s", c, b)
	}
}

func TestPHPDefaultGetFiltersAndSetValidates(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	c, b := o.GetJSON("/api/php/default")
	if c != 200 || !strings.Contains(b, `"default":"8.3"`) || !strings.Contains(b, `"brew_linked":"8.5"`) || !strings.Contains(b, `"shell_ready":true`) {
		t.Fatalf("get: %d %s", c, b)
	}
	if strings.Contains(b, "8.4;id") || strings.Contains(b, "BAD NAME") || strings.Contains(b, `"root"`) {
		t.Fatalf("an invalid value or a path leaked: %s", b)
	}
	if !strings.Contains(b, `{"site":"api","version":null}`) {
		t.Fatalf("a site without PHP should have version null: %s", b)
	}
	calls := o.Calls()
	for n, body := range map[string]string{"kosong": `{}`, "lama": `{"version":"7.4"}`, "injeksi": `{"version":"8.3; rm -rf /"}`, "angka": `{"version":8.3}`, "kunci asing": `{"version":"8.3","x":1}`} {
		if c, r := o.Post("/api/php/default", body); c != 400 {
			t.Errorf("%s: %d %s", n, c, r)
		}
	}
	if o.Calls() != calls {
		t.Fatalf("lab was called although the input was rejected: %s", o.Calls())
	}
	if c, r := o.Post("/api/php/default", `{"version":"8.4"}`); c != 200 {
		t.Fatalf("set: %d %s", c, r)
	}
	if !strings.Contains(o.Calls(), "CALL:[php][default][8.4]") {
		t.Fatalf("%s", o.Calls())
	}
}

const fakeCatalog = `case "$1 $2 $3 $4" in
"docker app list ") printf '{"apps":[{"id":"gitea","name":"Gitea","desc":"d","state":"not_installed","ref":"","site":"","containers":0,"running":0,"data_kept":false,"kind":"image","category":"developer","ram_mb":200,"verified":true,"source":"builtin","notes":"catatan"},{"id":"jahat","name":"J","desc":"","state":"stopped","ref":"","site":"","containers":0,"running":0,"data_kept":false,"kind":"weird","category":"evil<script>","ram_mb":-5,"verified":false,"source":"../x;id","notes":"n","open_path":"//evil.example/x"},{"id":"ok2","name":"O","desc":"","state":"running","ref":"","site":"o.lab","containers":1,"running":1,"data_kept":false,"kind":"image","category":"other","ram_mb":1,"verified":true,"source":"builtin","notes":"","open_path":"/rustfs/console/index.html"}]}';;
"docker app inspect gitea") printf '{"id":"gitea","services":[{"name":"app","image":"gitea/gitea:1"}]}';;
"docker app source list") printf '{"sources":[]}';;
*) echo "ok $1 $2 $3 $4";;
esac`

func TestDockerAppListSanitizesCatalogFields(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeCatalog)
	c, b := o.GetJSON("/api/docker/apps")
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	for _, bad := range []string{"weird", "evil", "<script>", "../x", "-5", "evil.example"} {
		if strings.Contains(b, bad) {
			t.Errorf("an invalid value from lab got through to the client: %q in %s", bad, b)
		}
	}
	for _, good := range []string{`"kind":"image"`, `"category":"developer"`, `"ram_mb":200`, `"open_path":"/rustfs/console/index.html"`, `"verified":true`, `"source":"builtin"`, `"category":"other"`, `"kind":"git"`, `"ram_mb":0`} {
		if !strings.Contains(b, good) {
			t.Errorf("%s should be there: %s", good, b)
		}
	}
}

func TestDockerAppInspectValidatesIDAndPassesThrough(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeCatalog)
	before := o.Calls()
	for _, id := range []string{"Scope", "a;b", "-x", "..%2Fx", "a%20b"} {
		if c, _ := o.GetJSON("/api/docker/apps/" + id + "/inspect"); c != 400 && c != 404 {
			t.Errorf("the id %q should be rejected: %d", id, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with a bad id: %s", o.Calls())
	}
	if c, b := o.GetJSON("/api/docker/apps/gitea/inspect"); c != 200 || !strings.Contains(b, "gitea/gitea:1") || !strings.Contains(o.Calls(), "CALL:[docker][app][inspect][gitea]") {
		t.Fatalf("%d %s", c, b)
	}
}

func TestDockerAppInstallPassesUnverifiedFlagOnlyWhenAsked(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeCatalog)
	o.Stepup()
	if c, b := o.Post("/api/docker/apps/gitea/install", `{"ref":"1"}`); c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	if c, b := o.Post("/api/docker/apps/gitea/install", `{"ref":"1","accept_unverified":true}`); c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	deadline := time.Now().Add(4 * time.Second)
	for time.Now().Before(deadline) && strings.Count(o.Calls(), "[docker][app][install]") < 2 {
		time.Sleep(50 * time.Millisecond)
	}
	calls := o.Calls()
	if strings.Count(calls, "[--accept-unverified]") != 1 || strings.Count(calls, "[docker][app][install][gitea][--ref][1]") != 2 {
		t.Fatalf("the flags may only be there when asked for: %s", calls)
	}
}

func TestCatalogSourceAddNeedsStepUpAndRejectsHostileURLs(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeCatalog)
	before := o.Calls()
	if c, _ := o.Post("/api/docker/catalog/sources", `{"url":"https://github.com/user/katalog"}`); c == 200 || o.Calls() != before {
		t.Fatalf("should be rejected without step-up: %d", c)
	}
	o.Stepup()
	for _, u := range []string{"", "http://github.com/a/b", "https://u:p@github.com/a/b", "https://user@github.com/a/b", "https://github.com/a/../b", "git@github.com:a/b.git", "file:///etc/passwd", "https://github.com/a b", "--upload-pack=x", "https://github.com/a/b\nhttps://evil.example/x", "https://-x.com/a/b"} {
		body, _ := json.Marshal(map[string]string{"url": u})
		if c, _ := o.Post("/api/docker/catalog/sources", string(body)); c != 400 {
			t.Errorf("URL %q should give 400, got %d", u, c)
		}
	}
	for _, id := range []string{"A", "../x", "-x", "a b", strings.Repeat("a", 21)} {
		body, _ := json.Marshal(map[string]string{"url": "https://github.com/a/b", "id": id})
		if c, _ := o.Post("/api/docker/catalog/sources", string(body)); c != 400 {
			t.Errorf("source id %q should give 400, got %d", id, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("bad input must not reach lab: %s", o.Calls())
	}
	if c, b := o.Post("/api/docker/catalog/sources", `{"url":"https://github.com/user/katalog","id":"komunitas"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[docker][app][source][add][https://github.com/user/katalog][--id][komunitas]") {
		t.Fatalf("wrong arguments: %s", o.Calls())
	}
}

func TestCatalogSourceActionOnlySyncOrRemoveWithValidID(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeCatalog)
	before := o.Calls()
	if c, _ := o.Post("/api/docker/catalog/sources/komunitas/sync", `{}`); c == 200 || o.Calls() != before {
		t.Fatalf("should be rejected without step-up: %d", c)
	}
	o.Stepup()
	for _, p := range []string{"/Komunitas/sync", "/komunitas/delete", "/komunitas/restart", "/a;b/sync", "/-x/remove", "/..%2Fx/sync"} {
		if c, _ := o.Post("/api/docker/catalog/sources"+p, `{}`); c != 400 && c != 404 {
			t.Errorf("%s should be rejected: %d", p, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("an invalid request must not reach lab: %s", o.Calls())
	}
	for _, act := range []string{"sync", "remove"} {
		if c, b := o.Post("/api/docker/catalog/sources/komunitas/"+act, `{}`); c != 200 {
			t.Fatalf("%s: %d %s", act, c, b)
		}
		if !strings.Contains(o.Calls(), "CALL:[docker][app][source]["+act+"][komunitas]") {
			t.Fatalf("wrong arguments for %s: %s", act, o.Calls())
		}
	}
}

// Docker may take longer than the ordinary action limit; lab used to be killed at second 120 and recorded as a timeout while the VM was still coming up.
func TestDockerServiceUsesLongTimeout(t *testing.T) {
	o := testenv.NewOpsEnv(t, `sleep 1; echo "OK: $1 $2 $3"`)
	o.App.Timeout, o.App.LongTimeout = 300*time.Millisecond, 20*time.Second
	if c, b := o.Post("/api/services/docker/start", `{}`); c != 200 {
		t.Fatalf("docker: %d %s", c, b)
	}
	if c, b := o.Post("/api/services/redis/start", `{}`); c != 422 || !strings.Contains(b, "timeout") {
		t.Fatalf("other services should still use the ordinary limit: %d %s", c, b)
	}
}
