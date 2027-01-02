package server_test

// Security checks that read the route table, so a new route is tested as well without adding a test.

import (
	"encoding/json"
	"go/ast"
	"go/parser"
	"go/token"
	"net/http"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"runtime"
	"slices"
	"sort"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

var pathParamRE = regexp.MustCompile(`\{[a-z_]+\}`)

func routePath(rt core.Route) string { return pathParamRE.ReplaceAllString(rt.Path, "x") }

// Mutating routes that a read-only account may use: they only concern its own account.
var viewerMay = map[string]bool{
	"/api/auth/logout": true, "/api/auth/stepup": true, "/api/me/password": true, "/api/me/2fa/setup": true, "/api/me/2fa/enable": true,
	"/api/me/2fa/disable": true, "/api/me/devices/revoke": true, "/api/me/sessions/revoke": true, "/api/me/sessions/revoke-others": true,
	"/api/security/new-logins/ack": true, "/api/alerts/read": true, "/api/me/lang": true, "/api/me/profile": true,
}

func TestEveryMutatingRouteRejectsReadOnlyAccounts(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	before := o.Calls()
	for _, rt := range server.Routes() {
		if rt.Method == "GET" || rt.Level == core.Public || rt.Level == core.Pwd || viewerMay[rt.Path] {
			continue
		}
		if c, b := o.Post(routePath(rt), `{}`); c != 403 || !strings.Contains(b, "hanya-baca") {
			t.Errorf("%s: a read-only account got %d %s", rt.Path, c, b)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called by a read-only account: %s", o.Calls()[len(before):])
	}
}

func TestEveryMutatingRouteNeedsCSRFTokenAndSameOrigin(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	before := o.Calls()
	evil := []map[string]string{{"Origin": "https://evil.example"}, {"Origin": "https://demo.lab"}, {"Origin": "null"}, {"Origin": "http://panel.lab"},
		{"Origin": "", "Sec-Fetch-Site": "cross-site"}, {"Origin": "", "Sec-Fetch-Site": "same-site"}}
	for _, rt := range server.Routes() {
		if rt.Method == "GET" {
			continue
		}
		cookie, p := o.Cookie, routePath(rt)
		if rt.Level == core.Pwd {
			cookie = testenv.CookieOf(o.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil))
		}
		if rt.Level != core.Public {
			for _, csrf := range []string{"", "salah"} {
				if w := o.Do("POST", p, `{}`, cookie, csrf, nil); w.Code != 403 {
					t.Errorf("%s with the CSRF token %q: %d", rt.Path, csrf, w.Code)
				}
			}
		}
		for _, h := range evil {
			if w := o.Do("POST", p, `{}`, cookie, o.Csrf, h); w.Code != 403 {
				t.Errorf("%s from another site (%v): %d", rt.Path, h, w.Code)
			}
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil: %s", o.Calls()[len(before):])
	}
}

// What SECURITY.md and chapter 11 of the guide promise to be "never available through a token", also for the scope full.
func neverViaToken(method, p string) bool {
	for _, pre := range []string{"/api/auth/", "/api/me/", "/api/security/", "/api/accounts", "/api/dbroot/", "/api/notify"} {
		if strings.HasPrefix(p, pre) {
			return true
		}
	}
	if strings.HasSuffix(p, "/creds") || strings.HasSuffix(p, "/env") || strings.HasPrefix(p, "/api/public/") || strings.HasSuffix(p, "/public/fixed") || strings.HasSuffix(p, "/preview/net") {
		return true
	}
	if method != "GET" {
		for _, sub := range []string{"/dbusers", "/api/hw/", "/api/exposure/", "/api/clean/", "/api/restore/"} {
			if strings.Contains(p, sub) {
				return true
			}
		}
	}
	return false
}

func TestTokensStayWithinTheirScope(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	read, _ := o.MkToken("read")
	full, _ := o.MkToken("full")
	before := o.Calls()
	for _, rt := range server.Routes() {
		if rt.Level == core.Public {
			continue
		}
		p := routePath(rt)
		if rt.Method != "GET" {
			if c, b := o.Bearer(rt.Method, p, `{}`, read); c != 403 && c != 401 {
				t.Errorf("token read %s %s: %d %s", rt.Method, rt.Path, c, b)
			}
		}
		if neverViaToken(rt.Method, rt.Path) {
			if c, b := o.Bearer(rt.Method, p, `{}`, full); c != 403 && c != 401 {
				t.Errorf("a full token reaches the session-only route %s %s: %d %s", rt.Method, rt.Path, c, b)
			}
			if rt.Level == core.Full && core.TokenAllowed(rt.Method, p) {
				t.Errorf("%s %s should be closed to tokens", rt.Method, rt.Path)
			}
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil: %s", o.Calls()[len(before):])
	}
}

// GET /api/routes, docs/openapi.json and chapter 11 of the guide take the token scope from core.TokenScope. What it says must match what the handlers do:
// agents plan from that list, and the owner picks the scope of a token from it.
func TestTokenScopeMatchesTheHandlers(t *testing.T) {
	for _, rt := range server.Routes() {
		scope, only := core.TokenScope(rt.Method, rt.Path)
		if rt.Level != core.Full || scope == "" {
			continue
		}
		if reaches(rt, "AdminOnly", "HumanOnly") {
			t.Errorf("%s %s: its handler refuses every token; close it in core.TokenAllowed", rt.Method, rt.Path)
		}
		if asks := reachesStepUp(rt); rt.Method != "GET" && !asks && (scope != "operate" || only != nil) {
			t.Errorf("%s does not ask for the password again; list it in operateRoutes without an action name", rt.Path)
		} else if asks && scope == "operate" && only == nil {
			t.Errorf("%s asks for the password again; remove it from operateRoutes, or name the actions that do not ask for it", rt.Path)
		}
	}
}

// Routes where "operate" is enough for only some of the actions, proven with real requests.
func TestOperateTokenRunsOnlyTheListedActions(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	tok, _ := o.MkToken("operate")
	refused := func(path, body string) bool {
		c, b := o.Bearer("POST", path, body, tok)
		return c == 403 && strings.Contains(b, "err.core.action_needs_full_level")
	}
	for pat, c := range map[string]struct{ base, stop string }{
		"/api/sites/{name}/{action}":           {"/api/sites/demo/", "disable"},
		"/api/services/{id}/{action}":          {"/api/services/nginx/", "stop"},
		"/api/tun/{action}":                    {"/api/tun/", "trial"},
		"/api/egress/{id}/{action}":            {"/api/egress/tor/", "remove"},
		"/api/docker/containers/{id}/{action}": {"/api/docker/containers/web/", "remove"},
	} {
		_, only := core.TokenScope("POST", pat)
		for _, act := range only {
			if refused(c.base+act, `{}`) {
				t.Errorf("%s%s should only need operate", c.base, act)
			}
		}
		if len(only) == 0 || !refused(c.base+c.stop, `{"confirm":"web"}`) && !refused(c.base+c.stop, `{}`) {
			t.Errorf("%s%s should need full", c.base, c.stop)
		}
	}
	if refused("/api/docker/power", `{"action":"start"}`) || !refused("/api/docker/power", `{"action":"stop"}`) {
		t.Error("/api/docker/power: start should only need operate, stop should need full")
	}
	if refused("/api/sites/demo/public/https", `{"on":true}`) || !refused("/api/sites/demo/public/https", `{"on":false}`) {
		t.Error("/public/https: on should only need operate, off should need full")
	}
}

// App and PHP logs can hold visitor data. A read token (agents, monitoring) only gets the nginx logs, and the route list says so.
func TestReadTokenGetsOnlyTheNginxLogs(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	logs := filepath.Join(o.Home, "Developer/proj/storage/logs")
	if err := os.MkdirAll(logs, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(logs, "laravel.log"), []byte("isi-log-aplikasi\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	o.Stepup()
	_, only := core.TokenScope("GET", "/api/sites/{name}/logs")
	for _, scope := range []string{"read", "operate", "full"} {
		tok, _ := o.MkToken(scope)
		for _, kind := range []string{"access", "error", "app", "php"} {
			code, body := o.Bearer("GET", "/api/sites/demo/logs?kind="+kind, "", tok)
			want := 200
			if scope != "full" && !slices.Contains(only, kind) {
				want = 403
			}
			if code != want || kind == "app" && (code == 200) != strings.Contains(body, "isi-log-aplikasi") {
				t.Errorf("%s token, %s log: %d %s", scope, kind, code, body)
			}
		}
	}
	if _, body := o.GetJSON("/api/routes"); !strings.Contains(body, `"path":"/api/sites/{name}/logs","min_scope":"read","min_actions":["access","error"]`) {
		t.Error("GET /api/routes does not mention the limit on site logs")
	}
}

// Mutating routes without step-up verification. Every other POST route must get to RequireStepUp (directly or through RunSudo). Adding a line here is a
// conscious statement that the action may be run from a session that was left open and by a token with the scope operate.
var noStepUp = map[string]string{
	"/api/auth/login": "masuk", "/api/auth/totp": "masuk", "/api/auth/logout": "keluar", "/api/auth/stepup": "verifikasi itu sendiri",
	"/api/me/2fa/enable": "didahului setup yang meminta kata sandi", "/api/me/2fa/disable": "meminta kata sandi dan kode sekaligus",
	"/api/me/tokens/revoke": "mengurangi akses", "/api/me/devices/revoke": "mengurangi akses", "/api/me/lang": "tampilan", "/api/me/profile": "tampilan",
	"/api/settings": "nama dan tema", "/api/setup/card": "tampilan", "/api/menubar/offer": "tampilan", "/api/security/new-logins/ack": "tanda sudah dilihat", "/api/alerts/read": "tanda sudah dilihat",
	"/api/repos/mute": "pengingat saja", "/api/pkgs/audit/mute": "pengingat saja", "/api/pkgs/audit/auto": "pemeriksaan yang hanya membaca",

	"/api/sites": "menambah", "/api/sites/{name}/public/off": "menutup akses", "/api/sites/{name}/preview/keep": "pengingat saja",
	"/api/sites/{name}/isolate/on": "mengurangi akses situs", "/api/sites/{name}/isolate/revoke": "mengurangi akses situs",
	"/api/sites/new": "menambah", "/api/deploy/key": "membuat kunci sekali; yang dijawab hanya kunci publiknya", "/api/deploy/host/check": "membaca",
	"/api/db": "menambah", "/api/db/{engine}/{name}/dump": "menambah berkas backup",
	"/api/sys/disk/recount": "membaca", "/api/sys/vol/scan": "membaca", "/api/domain/check": "membaca", "/api/doh/test": "membaca", "/api/warp/ip": "membaca", "/api/waf/auto/look": "membaca", "/api/waf/lists/update": "memperbarui daftar yang sudah disetujui, paling cepat sejam sekali",
	"/api/firewall/confirm": "langkah pelindung setelah aturan yang sudah diverifikasi", "/api/warp/connect": "sakelar koneksi", "/api/warp/disconnect": "sakelar koneksi",
	"/api/clean/scan": "membaca", "/api/clean/preview": "membaca", "/api/clean/apps/scan": "membaca", "/api/clean/purge/scan": "membaca", "/api/clean/large/scan": "membaca",
	"/api/exposure/allow": "tanda", "/api/exposure/revoke": "tanda", "/api/hw/thresholds": "ambang peringatan", "/api/notify/test": "pesan uji", "/api/notify/weekly/send": "pesan ringkasan ke ponsel sendiri",
	"/api/notify/telegram/test": "pesan uji", "/api/notify/telegram/chats": "membaca",
	"/api/php/default": "versi terpasang", "/api/php/{version}/install": "katalog tertutup",
	"/api/runtime/{tool}/{version}/install": "katalog tertutup", "/api/runtime/{tool}/{version}/use": "versi terpasang",
	"/api/tasks/{kind}/{name}/restart": "tugas yang sudah disetujui",
	"/api/packages/remove/preview":     "membaca", "/api/packages/autoremove/preview": "membaca",
}

func TestEveryMutatingRouteAsksForThePasswordAgainOrSaysWhyNot(t *testing.T) {
	seen := map[string]bool{}
	for _, rt := range server.Routes() {
		if rt.Method == "GET" {
			continue
		}
		seen[rt.Path] = true
		asks, why := reachesStepUp(rt), noStepUp[rt.Path]
		switch {
		case !asks && why == "":
			t.Errorf("%s does not ask for the password again; call a.RequireStepUp, or list it in noStepUp together with the reason", rt.Path)
		case asks && why != "":
			t.Errorf("%s already asks for the password again; remove it from noStepUp", rt.Path)
		}
	}
	for p := range noStepUp {
		if !seen[p] {
			t.Errorf("noStepUp contains a route that does not exist: %s", p)
		}
	}
}

// Valid requests for routes whose fields are not covered by the general values in fuzz_test.go: "<real path> <JSON body>". {ID12} = 12 hexadecimal digits.
var stepUpSamples = map[string]string{
	"/api/db/{engine}/upgrade":                      `/api/db/mysql/upgrade {"version":"9.5","mode":"rehearse","confirm":"mysql@9.5"}`,
	"/api/db/{engine}/slow":                         `/api/db/pgsql/slow {"action":"on","confirm":"pgsql"}`,
	"/api/sites/{name}/config":                      `/api/sites/api/config {"content":"server { listen 80; server_name api.lab; include {NGINX}/snippets/tailnet_only.conf; }","sha":"{SHA}"}`,
	"/api/sites/{name}/settings":                    `/api/sites/api/settings {"mode":"proxy","target":"3999","max_body_mb":64,"read_timeout_s":60,"replace":true}`,
	"/api/roles":                                    `/api/roles {"name":"uji","rights":["view"]}`,
	"/api/roles/{id}":                               `/api/roles/r2 {"name":"uji","rights":["view"]}`,
	"/api/roles/{id}/enable":                        `/api/roles/r2/enable {}`,
	"/api/roles/{id}/disable":                       `/api/roles/r2/disable {}`,
	"/api/roles/{id}/remove":                        `/api/roles/r2/remove {"confirm":"Deploy"}`,
	"/api/sites/{name}/{action}":                    `/api/sites/demo/disable {}`,
	"/api/sites/{name}/public/on":                   `/api/sites/demo/public/on {"ttl_min":60,"ack":true}`,
	"/api/sites/{name}/public/time":                 `/api/sites/demo/public/time {"forever":true}`,
	"/api/sites/{name}/remove":                      `/api/sites/demo/remove {"confirm":"demo","copies":["demo-feature-login-baru-12","demo-fix-ongkir"]}`,
	"/api/sites/{name}/previews":                    `/api/sites/demo/previews {"branch":"feature/keranjang","data":"copy","uploads":true}`,
	"/api/sites/{name}/previews/settings":           `/api/sites/demo/previews/settings {"auto":true,"steps":["composer_install"]}`,
	"/api/sites/{name}/preview/update":              `/api/sites/demo-fix-ongkir/preview/update {}`,
	"/api/sites/{name}/preview/refill":              `/api/sites/demo-feature-login-baru-12/preview/refill {}`,
	"/api/sites/{name}/preview/net":                 `/api/sites/demo-fix-ongkir/preview/net {"for":"1h"}`,
	"/api/sites/{name}/preview/remove":              `/api/sites/demo-fix-ongkir/preview/remove {"confirm":"demo-fix-ongkir"}`,
	"/api/sites/{name}/public/fixed":                `/api/sites/demo/public/fixed {"host":"toko","ack":true}`,
	"/api/sites/{name}/public/https":                `/api/sites/demo/public/https {"on":false}`,
	"/api/sites/{name}/isolate/allow":               `/api/sites/demo/isolate/allow {"kind":"read","what":"/srv/data"}`,
	"/api/public/domain":                            `/api/public/domain {"domain":"contoh.com"}`,
	"/api/public/domain/remove":                     `/api/public/domain/remove {"confirm":"contoh.com"}`,
	"/api/public/hook":                              `/api/public/hook {"on":true,"ack":true}`,
	"/api/jobs/{id}/delete":                         `/api/jobs/{JOB}/delete {}`,
	"/api/jobs/delete":                              `/api/jobs/delete {"scope":"done"}`,
	"/api/php/{version}/ext/{name}/{action}":        `/api/php/8.3/ext/redis/enable {}`,
	"/api/php/{version}/ini":                        `/api/php/8.3/ini {"values":{"memory_limit":"256M"}}`,
	"/api/composer/{action}":                        `/api/composer/update {}`,
	"/api/sites/{name}/deploy":                      `/api/sites/demo/deploy {"steps":["git_pull"]}`,
	"/api/sites/{name}/hook":                        `/api/sites/demo/hook {"enabled":true,"branch":"main","steps":["git_pull"]}`,
	"/api/sites/git":                                `/api/sites/git {"name":"baru","url":"https://git.contoh.example/tim/toko.git","branch":"main"}`,
	"/api/sites/app":                                `/api/sites/app {"name":"baru","folder":"proj","kind":"node","run":"npm start","env":{"SESSION_SECRET":"x"}}`,
	"/api/sites/replaced":                           `/api/sites/replaced {"id":"toko-20260101-000000","action":"purge","confirm":"toko"}`,
	"/api/sites/{name}/laravel":                     `/api/sites/demo/laravel {"db":"mariadb"}`,
	"/api/sites/{name}/deploy/key":                  `/api/sites/demo/deploy/key {"use":"deploy"}`,
	"/api/deploy/host/accept":                       `/api/deploy/host/accept {"host":"git.contoh.example","fingerprint":"SHA256:QUFBQSBiYXJpcyBjb250b2ggdW50dWsgdGVzIHNhamE"}`,
	"/api/backups/delete":                           `/api/backups/delete {"names":["20260101-000000"]}`,
	"/api/installer":                                `/api/installer {"kind":"go","name":"baru"}`,
	"/api/redis/get":                                `/api/redis/get {"db":"0","key":"k"}`,
	"/api/redis/del":                                `/api/redis/del {"db":"0","key":"k"}`,
	"/api/me/password":                              `/api/me/password {"current":"kata-sandi-panjang-123","new":"kata-sandi-lain-456"}`,
	"/api/me/sessions/revoke":                       `/api/me/sessions/revoke {"id":99999}`,
	"/api/sys/kill":                                 `/api/sys/kill {"pid":4242}`,
	"/api/sys/drive":                                `/api/sys/drive {"action":"unmount","id":"disk9s1"}`,
	"/api/docker/containers/{id}/{action}":          `/api/docker/containers/nginx/remove {"confirm":"nginx"}`,
	"/api/docker/power":                             `/api/docker/power {"action":"stop"}`,
	"/api/docker/location/move":                     `/api/docker/location/move {"target":"internal"}`,
	"/api/docker/location/forget-backup":            `/api/docker/location/forget-backup {"confirm":"hapus"}`,
	"/api/docker/apps/{id}/install":                 `/api/docker/apps/nginx/install {"ref":"1.27"}`,
	"/api/docker/apps/{id}/remove":                  `/api/docker/apps/nginx/remove {}`,
	"/api/docker/catalog/sources/{id}/{action}":     `/api/docker/catalog/sources/user/sync {}`,
	"/api/docker/compose/{project}/{action}":        `/api/docker/compose/proj/down {}`,
	"/api/backups/extract":                          `/api/backups/extract {"name":"20260101-000000","part":"developer","path":"proj"}`,
	"/api/dbcfg/{engine}":                           `/api/dbcfg/redis {"values":{"maxmemory":"64mb"}}`,
	"/api/accounts/{name}/role":                     `/api/accounts/budi/role {"role":"viewer"}`,
	"/api/accounts/{name}/disable":                  `/api/accounts/budi/disable {}`,
	"/api/accounts/{name}/enable":                   `/api/accounts/budi/enable {}`,
	"/api/accounts/{name}/reset":                    `/api/accounts/budi/reset {}`,
	"/api/accounts/{name}/2fa-off":                  `/api/accounts/budi/2fa-off {}`,
	"/api/accounts/{name}/remove":                   `/api/accounts/budi/remove {"confirm":"budi"}`,
	"/api/db/{engine}/{name}/dbusers":               `/api/db/mysql/proj/dbusers {"user":"alice","privs":"ro","password":""}`,
	"/api/db/{engine}/{name}/dbusers/{user}/remove": `/api/db/mysql/proj/dbusers/alice/remove {"confirm":"alice"}`,
	"/api/backups/secrets":                          `/api/backups/secrets {"recipient":""}`,
	"/api/backups/folders":                          `/api/backups/folders {"path":"Documents/kerja","action":"add"}`,
	"/api/restore/drill":                            `/api/restore/drill {"name":"20260101-000000"}`,
	"/api/sites/{name}/queue":                       `/api/sites/demo/queue {"action":"retry","ids":["12"]}`,
	"/api/backups/location":                         `/api/backups/location {"loc":"internal"}`,
	"/api/backups/move":                             `/api/backups/move {"names":["20260101-000000"]}`,
	"/api/backups/prune":                            `/api/backups/prune {"keep":7,"days":0}`,
	"/api/backups/location/forget":                  `/api/backups/location/forget {"loc":"/Volumes/Data/backup"}`,
	"/api/restore/check":                            `/api/restore/check {"loc":"internal","name":"20260101-000000"}`,
	"/api/restore/run":                              `/api/restore/run {"loc":"internal","name":"20260101-000000","sites":["demo"]}`,
	"/api/restore/kept":                             `/api/restore/kept {"id":"demo.20260101-000000","action":"undo"}`,
	"/api/firewall/rules":                           `/api/firewall/rules {"port":8080,"mode":"tailnet"}`,
	"/api/tun/setup":                                `/api/tun/setup {"password":"x"}`,
	"/api/tun/remove":                               `/api/tun/remove {"password":"x"}`,
	"/api/tun/{action}":                             `/api/tun/trial {}`,
	"/api/domain/finish":                            `/api/domain/finish {"password":"x"}`,
	"/api/domain/rollback":                          `/api/domain/rollback {"password":"x"}`,
	"/api/dns/lock":                                 `/api/dns/lock {"password":"x"}`,
	"/api/dns/unlock":                               `/api/dns/unlock {"password":"x"}`,
	"/api/doh/on":                                   `/api/doh/on {"password":"x","provider":"cloudflare"}`,
	"/api/egress/sources":                           `/api/egress/sources {"kind":"tor","name":"Tor"}`,
	"/api/egress/install-tool":                      `/api/egress/install-tool {"kind":"tor"}`,
	"/api/egress/{id}/servers":                      `/api/egress/akun/servers {"op":"remove","server":"{ID12}"}`,
	"/api/egress/{id}/{action}":                     `/api/egress/akun/use {}`,
	"/api/warp/install":                             `/api/warp/install {"password":"x"}`,
	"/api/warp/uninstall":                           `/api/warp/uninstall {"password":"x"}`,
	"/api/services/{id}/autostart":                  `/api/services/docker/autostart {"enabled":true}`,
	"/api/apps/{id}/remove":                         `/api/apps/mailpit/remove {"confirm":"mailpit"}`,
	"/api/history/retention":                        `/api/history/retention {"audit_days":90,"jobs_days":7,"apply_now":true}`,
	"/api/clean/apps/remove":                        `/api/clean/apps/remove {"ids":["ap:{ID12}"]}`,
	"/api/clean/agents/act":                         `/api/clean/agents/act {"action":"trash","ids":["la:{ID12}"]}`,
	"/api/clean/optimize/run":                       `/api/clean/optimize/run {"ids":["op:ql-cache"]}`,
	"/api/clean/purge/run":                          `/api/clean/purge/run {"ids":["pg:{ID12}"]}`,
	"/api/clean/installers/trash":                   `/api/clean/installers/trash {"ids":["in:{ID12}"]}`,
	"/api/clean/whitelist":                          `/api/clean/whitelist {"id":"nginx","protect":false}`,
	"/api/sites/{name}/deploy/rollback":             `/api/sites/demo/deploy/rollback {"id":"20260101-000000","what":"code"}`,
	"/api/waf/auto":                                 `/api/waf/auto {"on":true,"limit":10,"home":true}`,
	"/api/waf/auto/look":                            `/api/waf/auto/look {}`,
	"/api/waf/auto/release":                         `/api/waf/auto/release {"ip":"203.0.113.7","then":"allow"}`,
	"/api/public/emergency":                         `/api/public/emergency {"level":"maint"}`,
	"/api/waf/ip":                                   `/api/waf/ip {"action":"block","ip":"203.0.113.7"}`,
	"/api/sites/{name}/waf/body":                    `/api/sites/demo/waf/body {"mode":"block"}`,
	"/api/sites/{name}/waf/body/allow":              `/api/sites/demo/waf/body/allow {"rule":941100,"page":"/tulisan/simpan","field":"isi"}`,
	"/api/sites/{name}/waf/body/revoke":             `/api/sites/demo/waf/body/revoke {"rule":941100,"page":"/tulisan/simpan","field":"isi"}`,
	"/api/sites/{name}/attack":                      `/api/sites/demo/attack {"on":true,"for":"1h"}`,
	"/api/sites/{name}/attack/free":                 `/api/sites/demo/attack/free {"pages":["/api"]}`,
	"/api/waf/lists":                                `/api/waf/lists {"on":true,"sources":["spamhaus"]}`,
	"/api/waf/rule":                                 `/api/waf/rule {"action":"add","kind":"path","value":"/admin"}`,
	"/api/traffic/storage":                          `/api/traffic/storage {"keep":7,"raw":7}`,
	"/api/traffic/clear":                            `/api/traffic/clear {"site":"demo"}`,
	"/api/sites/{name}/waf":                         `/api/sites/demo/waf {"mode":"block"}`,
	"/api/sites/{name}/pages":                       `/api/sites/demo/pages {"code":"404","html":"<p>x</p>"}`,
	"/api/sites/{name}/maintenance":                 `/api/sites/demo/maintenance {"on":true,"note":"x"}`,
	"/api/notify":                                   `/api/notify {"min":"bad"}`,
	"/api/security/session-idle":                    `/api/security/session-idle {"minutes":60}`,
	"/api/runtime/{tool}/{version}/remove":          `/api/runtime/node/24/remove {"confirm":"node@24"}`,
	"/api/tasks/{kind}/{name}/remove":               `/api/tasks/worker/kerja/remove {"confirm":"kerja"}`,
	"/api/tasks/{kind}/{name}/edit":                 `/api/tasks/worker/kerja/edit {"type":"php","cmd":"php artisan queue:work --tries=3"}`,
	"/api/apps/{id}/install":                        `/api/apps/mailpit/install {}`,
	"/api/tasks/{kind}":                             `/api/tasks/worker {"name":"kerja","dir":"{WWW}/proj","cmd":"php artisan queue:work"}`,
	"/api/updates/apply":                            `/api/updates/apply {"target":"nginx","confirm":"nginx"}`,
	"/api/updates/auto":                             `/api/updates/auto {"enabled":true,"mode":"install","every":"daily","day":"sun","time":"03:00"}`,
}

// These need a state that this fake environment does not have; their guard is tested in the test file of their own domain.
var stepUpElsewhere = map[string]string{
	"/api/me/2fa/setup": "2FA sudah aktif", "/api/sites/{name}/restore": "butuh versi tersimpan", "/api/db/{engine}/{name}/restore": "butuh berkas dump",
	"/api/security/panel-access": "butuh daftar perangkat tailnet", "/api/egress/{id}/edit": "butuh tempelan akun",
}

// Proven with real requests: with valid fields but without verification, no command runs.
func TestStepUpRoutesRunNothingWithoutThePassword(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.SetCopies(testenv.PreviewRecord)
	o.App.Store.CreateAccount("budi", "x", []byte("x"), "viewer", 1)
	job := o.App.Store.AddJob("admin", "uji", "ok", "", 0, o.Now())
	names := map[string]string{"{engine}": "mysql", "{id}": "nginx", "{version}": "8.3", "{tool}": "node", "{user}": "alice", "{project}": "proj", "{name}": "demo", "{kind}": "worker", "{action}": "restart", "{part}": "redis"}
	fill := strings.NewReplacer("{ID12}", "0123456789ab", "{WWW}", o.App.Wwwroot, "{NGINX}", o.App.NginxDir, "{JOB}", testenv.Itoa(job), "{SHA}", crypto.Sha256hex(o.SiteConf("api")))
	for _, rt := range server.Routes() {
		if rt.Method == "GET" || noStepUp[rt.Path] != "" || stepUpElsewhere[rt.Path] != "" {
			continue
		}
		p := pathParamRE.ReplaceAllStringFunc(rt.Path, func(m string) string { return names[m] })
		body := baseline(routeFields(t, rt.H), "", "", routeVals[rt.Path])
		if x := stepUpSamples[rt.Path]; x != "" {
			p, body, _ = strings.Cut(fill.Replace(x), " ")
		}
		before := o.Calls()
		if c, b := o.Post(p, body); c != 403 || !strings.Contains(b, "kata sandi ulang") {
			t.Errorf("%s %s\n    should ask for the password again, got %d %s", p, body, c, b)
		}
		if n := o.Calls()[len(before):]; n != "" {
			t.Errorf("%s called lab before the step-up verification: %s", rt.Path, n)
		}
	}
}

// Valid requests for routes without step-up verification whose fields are also not covered by the general values in fuzz_test.go.
var plainSamples = map[string]string{
	"/api/sites":                       `/api/sites {"name":"baru","target":"3000"}`,
	"/api/sites/new":                   `/api/sites/new {"name":"baru","php":"8.4"}`,
	"/api/deploy/key":                  `/api/deploy/key {"site":"demo"}`,
	"/api/deploy/host/check":           `/api/deploy/host/check {"host":"git.contoh.example"}`,
	"/api/db":                          `/api/db {"engine":"mysql","name":"baru"}`,
	"/api/apps/{id}/install":           `/api/apps/mailpit/install {}`,
	"/api/doh/test":                    `/api/doh/test {"provider":"cloudflare"}`,
	"/api/sys/vol/scan":                `/api/sys/vol/scan {"mount":"/Volumes/Data"}`,
	"/api/warp/ip":                     `/api/warp/ip {}`,
	"/api/waf/lists/update":            `/api/waf/lists/update {}`,
	"/api/domain/check":                `/api/domain/check {"tld":"test"}`,
	"/api/sites/{name}/preview/keep":   `/api/sites/demo-fix-ongkir/preview/keep {}`,
	"/api/sites/{name}/isolate/revoke": `/api/sites/demo/isolate/revoke {"kind":"read","what":"/srv/data"}`,
	"/api/packages/remove/preview":     `/api/packages/remove/preview {"name":"wget"}`,
}

// Routes with a sample request that work inside the panel only.
var noLab = regexp.MustCompile(`^/api/(accounts|roles|me|jobs|notify|history|traffic|security/session-idle)(/|$)|/hook$`)

// Fields that are free text by design, with the "bad" values that may pass. They all arrive as one whole argument, never through a shell; newlines, NUL and
// values that can be read as an option are still refused.
var freeText = map[string]string{
	"/api/sites/{name}/previews.branch":      "zzsub zztick",                                 // Git takes $ ( ) and ` in the name of a branch
	"/api/redis/get.key":                     "zztrav zzabs zzsub zztick zzsemi zzglob zzq'", // name of a Redis key
	"/api/redis/del.key":                     "zztrav zzabs zzsub zztick zzsemi zzglob zzq'",
	"/api/egress/sources.name":               "zztrav zzabs zzsub zztick zzsemi zzglob zzq' zz space zzflag -zzrf", // display name, sent as --name=<value>
	"/api/waf/rule.value":                    "zzabs",                                                              // the address of a page, sent as --value=<value>
	"/api/sites/{name}/waf/body/allow.page":  "zzabs",                                                              // the address of a page, sent as --page=<value>
	"/api/sites/{name}/waf/body/revoke.page": "zzabs",
	"/api/sites/{name}/attack/free.pages[]":  "zzabs", // the address of a page, sent as --set=<value>
	"/api/sites/{name}/isolate/allow.what":   "zzabs", // the full path of a folder of this Mac; lab says which ones can never be allowed
	"/api/sites/{name}/isolate/revoke.what":  "zzabs",
	"/api/backups/folders.path":              "zz space",       // folder names have spaces
	"/api/backups/extract.path":              "zzabs zz space", // path inside the archive; a leading slash is dropped
}

// jsonLeaf: one text inside a JSON document; with returns that document with the text replaced.
type jsonLeaf struct {
	at   string
	with func(string) string
}

func jsonLeaves(doc string) (out []jsonLeaf) {
	var root any
	if json.Unmarshal([]byte(doc), &root) != nil {
		return nil
	}
	whole := func() string { b, _ := json.Marshal(root); return string(b) }
	var walk func(v any, at string, set func(any))
	walk = func(v any, at string, set func(any)) {
		switch x := v.(type) {
		case string:
			out = append(out, jsonLeaf{at, func(s string) string { set(s); return whole() }})
		case []any:
			for i := range x {
				walk(x[i], at+"[]", func(n any) { x[i] = n })
			}
		case map[string]any:
			keys := make([]string, 0, len(x))
			for k := range x {
				keys = append(keys, k)
			}
			sort.Strings(keys)
			for _, k := range keys {
				walk(x[k], at+"."+k, func(n any) { x[k] = n })
			}
		}
	}
	walk(root, "", nil)
	return out
}

// fuzz_test.go tests per key only the routes whose general request reaches lab. Here the base is a valid request for the route itself, and then one text is
// replaced with a bad value: option (-x), path (../), newline, NUL, quote, glob. None of them may get into the arguments of lab.
func TestHostileValuesNeverReachLabFromValidRequests(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.SetCopies(testenv.PreviewRecord)
	o.Stepup()
	fill := strings.NewReplacer("{ID12}", "0123456789ab", "{WWW}", o.App.Wwwroot, "{NGINX}", o.App.NginxDir, "{JOB}", "1", "{SHA}", crypto.Sha256hex(o.SiteConf("api")))
	reached, api := 0, o.SiteConf("api")
	for _, set := range []map[string]string{stepUpSamples, plainSamples} {
		for route, sample := range set {
			if noLab.MatchString(route) {
				continue
			}
			p, body, _ := strings.Cut(fill.Replace(sample), " ")
			o.SetFile("sites/api.conf", api) // two of the samples change it, and the order is not fixed
			before := len(o.Calls())
			c, b := o.Post(p, body)
			o.App.BG.Wait()
			if !strings.Contains(o.Calls()[before:], "CALL:") {
				t.Errorf("%s: its sample request no longer reaches lab (%d %s)", route, c, strings.TrimSpace(b))
				continue
			}
			reached++
			for i, l := range jsonLeaves(body) {
				for _, h := range hostileStrings {
					if strings.Contains(freeText[route+l.at], h.tag) {
						continue
					}
					bad := jsonLeaves(body)[i].with(h.val)
					before := len(o.Calls())
					w := o.Do("POST", p, bad, o.Cookie, o.Csrf, nil)
					o.App.BG.Wait()
					if w.Code >= 500 && w.Code != 502 {
						t.Errorf("%s %s=%s: %d", route, l.at, h.tag, w.Code)
					}
					if n := argvOnly(o.Calls()[before:]); strings.Contains(n, h.tag) {
						t.Errorf("%s%s: the bad value %s reached lab: %.200s", route, l.at, h.tag, n)
					}
				}
			}
		}
	}
	t.Logf("%d routes tested from a valid request that reaches lab", reached)
}

// reachesStepUp follows the handler (and the functions of the same package that it calls) through go/ast.
func reachesStepUp(rt core.Route) bool { return reaches(rt, "RequireStepUp", "RunSudo") }

func reaches(rt core.Route, names ...string) bool {
	full := runtime.FuncForPC(reflect.ValueOf((func(*core.App, http.ResponseWriter, *http.Request, *store.Session))(rt.H)).Pointer()).Name()
	_, rest, ok := strings.Cut(full, "/internal/")
	if !ok {
		return false
	}
	parts := strings.Split(rest, ".") // package.Function or package.Function.func1 (a handler made by another function)
	return callsAny(parts[0], parts[1], names, map[string]bool{})
}

var pkgFuncs = map[string]map[string]*ast.FuncDecl{}

func callsAny(pkg, fn string, names []string, seen map[string]bool) bool {
	if seen[fn] {
		return false
	}
	seen[fn] = true
	if pkgFuncs[pkg] == nil {
		pkgFuncs[pkg] = map[string]*ast.FuncDecl{}
		files, _ := filepath.Glob(filepath.Join("..", pkg, "*.go"))
		for _, f := range files {
			if strings.HasSuffix(f, "_test.go") {
				continue
			}
			src, _ := os.ReadFile(f)
			if tree, err := parser.ParseFile(token.NewFileSet(), f, src, 0); err == nil {
				for _, d := range tree.Decls {
					if fd, ok := d.(*ast.FuncDecl); ok && fd.Recv == nil && fd.Body != nil {
						pkgFuncs[pkg][fd.Name.Name] = fd
					}
				}
			}
		}
	}
	fd, found := pkgFuncs[pkg][fn], false
	if fd == nil {
		return false
	}
	ast.Inspect(fd.Body, func(n ast.Node) bool {
		switch x := n.(type) {
		case *ast.SelectorExpr:
			found = found || slices.Contains(names, x.Sel.Name)
		case *ast.CallExpr:
			if id, ok := x.Fun.(*ast.Ident); ok {
				found = found || callsAny(pkg, id.Name, names, seen)
			}
		}
		return !found
	})
	return found
}
