package server_test

// Pemeriksaan keamanan yang membaca tabel rute, jadi rute baru ikut teruji tanpa menambah tes.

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

// Rute pengubah yang boleh dipakai akun hanya-baca: hanya menyangkut akunnya sendiri.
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
			t.Errorf("%s: akun hanya-baca mendapat %d %s", rt.Path, c, b)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil oleh akun hanya-baca: %s", o.Calls()[len(before):])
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
					t.Errorf("%s dengan token CSRF %q: %d", rt.Path, csrf, w.Code)
				}
			}
		}
		for _, h := range evil {
			if w := o.Do("POST", p, `{}`, cookie, o.Csrf, h); w.Code != 403 {
				t.Errorf("%s dari situs lain (%v): %d", rt.Path, h, w.Code)
			}
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil: %s", o.Calls()[len(before):])
	}
}

// Yang dijanjikan SECURITY.md dan panduan bab 11 sebagai "tidak pernah tersedia lewat token", juga untuk tingkat full.
func neverViaToken(method, p string) bool {
	for _, pre := range []string{"/api/auth/", "/api/me/", "/api/security/", "/api/accounts", "/api/dbroot/", "/api/notify"} {
		if strings.HasPrefix(p, pre) {
			return true
		}
	}
	if strings.HasSuffix(p, "/creds") || strings.HasSuffix(p, "/env") {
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
				t.Errorf("token full mencapai rute khusus sesi %s %s: %d %s", rt.Method, rt.Path, c, b)
			}
			if rt.Level == core.Full && core.TokenAllowed(rt.Method, p) {
				t.Errorf("%s %s harus tertutup untuk token", rt.Method, rt.Path)
			}
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil: %s", o.Calls()[len(before):])
	}
}

// GET /api/routes, docs/openapi.json, dan panduan bab 11 mengambil tingkat token dari core.TokenScope. Yang tertulis di sana harus sama dengan yang
// dilakukan handler: agen menyusun rencana dari daftar itu, dan pemilik memilih tingkat token dari sana.
func TestTokenScopeMatchesTheHandlers(t *testing.T) {
	for _, rt := range server.Routes() {
		scope, only := core.TokenScope(rt.Method, rt.Path)
		if rt.Level != core.Full || scope == "" {
			continue
		}
		if reaches(rt, "AdminOnly", "HumanOnly") {
			t.Errorf("%s %s: handlernya menolak semua token; tutup di core.TokenAllowed", rt.Method, rt.Path)
		}
		if asks := reachesStepUp(rt); rt.Method != "GET" && !asks && (scope != "operate" || only != nil) {
			t.Errorf("%s tidak meminta kata sandi ulang; daftarkan di operateRoutes tanpa nama aksi", rt.Path)
		} else if asks && scope == "operate" && only == nil {
			t.Errorf("%s meminta kata sandi ulang; keluarkan dari operateRoutes, atau sebut aksi yang tidak memintanya", rt.Path)
		}
	}
}

// Rute yang hanya sebagian aksinya cukup dengan "operate", dibuktikan dengan permintaan sungguhan.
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
				t.Errorf("%s%s seharusnya cukup dengan operate", c.base, act)
			}
		}
		if len(only) == 0 || !refused(c.base+c.stop, `{"confirm":"web"}`) && !refused(c.base+c.stop, `{}`) {
			t.Errorf("%s%s seharusnya butuh full", c.base, c.stop)
		}
	}
	if refused("/api/docker/power", `{"action":"start"}`) || !refused("/api/docker/power", `{"action":"stop"}`) {
		t.Error("/api/docker/power: start cukup dengan operate, stop butuh full")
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

// Rute pengubah tanpa verifikasi kata sandi ulang. Setiap rute POST lain harus sampai ke RequireStepUp (langsung atau lewat RunSudo).
// Menambah baris di sini berarti menyatakan dengan sadar bahwa aksinya boleh dijalankan dari sesi yang ditinggal terbuka dan oleh token
// tingkat operate.
var noStepUp = map[string]string{
	"/api/auth/login": "masuk", "/api/auth/totp": "masuk", "/api/auth/logout": "keluar", "/api/auth/stepup": "verifikasi itu sendiri",
	"/api/me/2fa/enable": "didahului setup yang meminta kata sandi", "/api/me/2fa/disable": "meminta kata sandi dan kode sekaligus",
	"/api/me/tokens/revoke": "mengurangi akses", "/api/me/devices/revoke": "mengurangi akses", "/api/me/lang": "tampilan", "/api/me/profile": "tampilan",
	"/api/settings": "nama dan tema", "/api/setup/card": "tampilan", "/api/security/new-logins/ack": "tanda sudah dilihat", "/api/alerts/read": "tanda sudah dilihat",

	"/api/sites": "menambah", "/api/sites/{name}/settings": "pengaturan terstruktur, divalidasi", "/api/sites/{name}/public/off": "menutup akses",
	"/api/sites/new": "menambah", "/api/deploy/key": "membuat kunci sekali; yang dijawab hanya kunci publiknya", "/api/deploy/host/check": "membaca",
	"/api/db": "menambah", "/api/db/{engine}/{name}/dump": "menambah berkas backup",
	"/api/sys/disk/recount": "membaca", "/api/sys/vol/scan": "membaca", "/api/domain/check": "membaca", "/api/doh/test": "membaca", "/api/warp/ip": "membaca",
	"/api/firewall/confirm": "langkah pelindung setelah aturan yang sudah diverifikasi", "/api/warp/connect": "sakelar koneksi", "/api/warp/disconnect": "sakelar koneksi",
	"/api/clean/scan": "membaca", "/api/clean/preview": "membaca", "/api/clean/apps/scan": "membaca", "/api/clean/purge/scan": "membaca", "/api/clean/large/scan": "membaca",
	"/api/exposure/allow": "tanda", "/api/exposure/revoke": "tanda", "/api/hw/thresholds": "ambang peringatan", "/api/notify/test": "pesan uji",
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
			t.Errorf("%s tidak meminta kata sandi ulang; panggil a.RequireStepUp, atau daftarkan di noStepUp beserta alasannya", rt.Path)
		case asks && why != "":
			t.Errorf("%s sudah meminta kata sandi ulang; hapus dari noStepUp", rt.Path)
		}
	}
	for p := range noStepUp {
		if !seen[p] {
			t.Errorf("noStepUp memuat rute yang tidak ada: %s", p)
		}
	}
}

// Permintaan sah untuk rute yang isiannya tidak tercakup nilai umum di fuzz_test.go: "<path nyata> <badan JSON>". {ID12} = 12 digit heksadesimal.
var stepUpSamples = map[string]string{
	"/api/db/{engine}/upgrade":                      `/api/db/mysql/upgrade {"version":"9.5","mode":"rehearse","confirm":"mysql@9.5"}`,
	"/api/sites/{name}/config":                      `/api/sites/api/config {"content":"server { listen 80; server_name api.lab; include {NGINX}/snippets/tailnet_only.conf; }","sha":"{SHA}"}`,
	"/api/sites/{name}/{action}":                    `/api/sites/demo/disable {}`,
	"/api/sites/{name}/public/on":                   `/api/sites/demo/public/on {"ttl_min":60,"ack":true}`,
	"/api/jobs/{id}/delete":                         `/api/jobs/{JOB}/delete {}`,
	"/api/jobs/delete":                              `/api/jobs/delete {"scope":"done"}`,
	"/api/php/{version}/ext/{name}/{action}":        `/api/php/8.3/ext/redis/enable {}`,
	"/api/php/{version}/ini":                        `/api/php/8.3/ini {"values":{"memory_limit":"256M"}}`,
	"/api/composer/{action}":                        `/api/composer/update {}`,
	"/api/sites/{name}/deploy":                      `/api/sites/demo/deploy {"steps":["git_pull"]}`,
	"/api/sites/{name}/hook":                        `/api/sites/demo/hook {"enabled":true,"branch":"main","steps":["git_pull"]}`,
	"/api/sites/git":                                `/api/sites/git {"name":"baru","url":"https://git.contoh.example/tim/toko.git","branch":"main"}`,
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
	"/api/backups/location":                         `/api/backups/location {"loc":"internal"}`,
	"/api/backups/move":                             `/api/backups/move {"names":["20260101-000000"]}`,
	"/api/backups/prune":                            `/api/backups/prune {"keep":7,"days":0}`,
	"/api/backups/location/forget":                  `/api/backups/location/forget {"loc":"/Volumes/Data/backup"}`,
	"/api/restore/check":                            `/api/restore/check {"loc":"internal","name":"20260101-000000"}`,
	"/api/restore/run":                              `/api/restore/run {"loc":"internal","name":"20260101-000000","sites":["demo"]}`,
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
	"/api/notify":                                   `/api/notify {"min":"bad"}`,
	"/api/security/session-idle":                    `/api/security/session-idle {"minutes":60}`,
	"/api/runtime/{tool}/{version}/remove":          `/api/runtime/node/24/remove {"confirm":"node@24"}`,
	"/api/tasks/{kind}/{name}/remove":               `/api/tasks/worker/kerja/remove {"confirm":"kerja"}`,
	"/api/apps/{id}/install":                        `/api/apps/mailpit/install {}`,
	"/api/tasks/{kind}":                             `/api/tasks/worker {"name":"kerja","dir":"{WWW}/proj","cmd":"php artisan queue:work"}`,
	"/api/updates/apply":                            `/api/updates/apply {"target":"nginx","confirm":"nginx"}`,
	"/api/updates/auto":                             `/api/updates/auto {"enabled":true,"mode":"install","every":"daily","day":"sun","time":"03:00"}`,
}

// Butuh keadaan yang tidak ada di lingkungan tiruan ini; penjaganya diuji di berkas tes domainnya masing-masing.
var stepUpElsewhere = map[string]string{
	"/api/me/2fa/setup": "2FA sudah aktif", "/api/sites/{name}/restore": "butuh versi tersimpan", "/api/db/{engine}/{name}/restore": "butuh berkas dump",
	"/api/security/panel-access": "butuh daftar perangkat tailnet", "/api/egress/{id}/edit": "butuh tempelan akun",
}

// Dibuktikan dengan permintaan sungguhan: dengan isian sah tetapi tanpa verifikasi, tidak ada perintah yang berjalan.
func TestStepUpRoutesRunNothingWithoutThePassword(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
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
			t.Errorf("%s %s\n    harus meminta kata sandi ulang, dapat %d %s", p, body, c, b)
		}
		if n := o.Calls()[len(before):]; n != "" {
			t.Errorf("%s memanggil lab sebelum verifikasi ulang: %s", rt.Path, n)
		}
	}
}

// Permintaan sah untuk rute tanpa verifikasi ulang yang isiannya juga tidak tercakup nilai umum di fuzz_test.go.
var plainSamples = map[string]string{
	"/api/sites":                   `/api/sites {"name":"baru","target":"3000"}`,
	"/api/sites/new":               `/api/sites/new {"name":"baru","php":"8.4"}`,
	"/api/deploy/key":              `/api/deploy/key {"site":"demo"}`,
	"/api/deploy/host/check":       `/api/deploy/host/check {"host":"git.contoh.example"}`,
	"/api/db":                      `/api/db {"engine":"mysql","name":"baru"}`,
	"/api/apps/{id}/install":       `/api/apps/mailpit/install {}`,
	"/api/doh/test":                `/api/doh/test {"provider":"cloudflare"}`,
	"/api/sys/vol/scan":            `/api/sys/vol/scan {"mount":"/Volumes/Data"}`,
	"/api/warp/ip":                 `/api/warp/ip {}`,
	"/api/domain/check":            `/api/domain/check {"tld":"test"}`,
	"/api/packages/remove/preview": `/api/packages/remove/preview {"name":"wget"}`,
}

// Rute dengan contoh permintaan yang bekerja di dalam panel saja.
var noLab = regexp.MustCompile(`^/api/(accounts|me|jobs|notify|history|security/session-idle)(/|$)|/hook$`)

// Isian yang memang teks bebas, dengan nilai "buruk" yang boleh lewat. Semuanya sampai sebagai satu argumen utuh, tidak pernah lewat shell; baris baru, NUL,
// dan nilai yang bisa dibaca sebagai opsi tetap ditolak.
var freeText = map[string]string{
	"/api/redis/get.key":        "zztrav zzabs zzsub zztick zzsemi zzglob zzq'", // nama kunci Redis
	"/api/redis/del.key":        "zztrav zzabs zzsub zztick zzsemi zzglob zzq'",
	"/api/egress/sources.name":  "zztrav zzabs zzsub zztick zzsemi zzglob zzq' zz space zzflag -zzrf", // nama tampilan, dikirim sebagai --name=<nilai>
	"/api/backups/extract.path": "zzabs zz space",                                                     // jalur di dalam arsip; garis miring di depan dibuang
}

// jsonLeaf: satu teks di dalam dokumen JSON; with mengembalikan dokumen itu dengan teksnya diganti.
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

// fuzz_test.go menguji per kunci hanya rute yang permintaan umumnya mencapai lab. Di sini dasarnya adalah permintaan sah untuk rute itu sendiri, lalu satu
// teks diganti nilai buruk: opsi (-x), jalur (../), baris baru, NUL, kutip, glob. Tidak satu pun boleh sampai ke argumen lab.
func TestHostileValuesNeverReachLabFromValidRequests(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	fill := strings.NewReplacer("{ID12}", "0123456789ab", "{WWW}", o.App.Wwwroot, "{NGINX}", o.App.NginxDir, "{JOB}", "1", "{SHA}", crypto.Sha256hex(o.SiteConf("api")))
	reached := 0
	for _, set := range []map[string]string{stepUpSamples, plainSamples} {
		for route, sample := range set {
			if noLab.MatchString(route) {
				continue
			}
			p, body, _ := strings.Cut(fill.Replace(sample), " ")
			before := len(o.Calls())
			c, b := o.Post(p, body)
			o.App.BG.Wait()
			if !strings.Contains(o.Calls()[before:], "CALL:") {
				t.Errorf("%s: contoh permintaannya tidak lagi mencapai lab (%d %s)", route, c, strings.TrimSpace(b))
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
						t.Errorf("%s%s: nilai buruk %s sampai ke lab: %.200s", route, l.at, h.tag, n)
					}
				}
			}
		}
	}
	t.Logf("%d rute diuji dari permintaan sah yang mencapai lab", reached)
}

// reachesStepUp menelusuri handler (dan fungsi sepaket yang dipanggilnya) lewat go/ast.
func reachesStepUp(rt core.Route) bool { return reaches(rt, "RequireStepUp", "RunSudo") }

func reaches(rt core.Route, names ...string) bool {
	full := runtime.FuncForPC(reflect.ValueOf((func(*core.App, http.ResponseWriter, *http.Request, *store.Session))(rt.H)).Pointer()).Name()
	_, rest, ok := strings.Cut(full, "/internal/")
	if !ok {
		return false
	}
	parts := strings.Split(rest, ".") // paket.Fungsi atau paket.Fungsi.func1 (handler yang dibuat fungsi lain)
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
