package testenv

import (
	"bytes"
	"context"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"errors"
	"io"
	"math/big"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"golang.org/x/crypto/argon2"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/system"
)

const fakeApps = `case "$1 $2" in
"service list") printf '[{"id":"nginx","label":"nginx","group":"Web server","kind":"brew","version":"1.31.8","state":"running","port":443,"installed":true,"ctl":true,"optional":false,"desc":"x","has_log":true},{"id":"redis","label":"Redis","group":"Cache","kind":"brew","version":"8","state":"HACKED<script>","installed":true,"ctl":true,"optional":false,"desc":"","has_log":true}]';;
"service logs") echo "log token=RAHASIA123";;
*) echo "ok $1 $2";;
esac`

const fakeFirewall = `case "$1 $2" in
"firewall status") printf '{"helper":{"installed":true,"reachable":true,"version":1,"outdated":false,"pf_enabled":true,"active":[8080],"pending":null,"error":""},"rustdesk_legacy":false,"ports":[{"port":8080,"mode":"tailnet"}],"port_tertulis_diblokir":[8080]}';;
"firewall block") echo "OK: port diblokir";;
"firewall unblock") echo "OK: port dibuka";;
"firewall confirm") echo "OK: dikonfirmasi";;
"firewall install") if [ "$line" = "salah" ]; then echo "macpanel: password sudo salah" >&2; exit 3; fi; echo "OK terpasang, pw=$line";;
"firewall uninstall") echo "OK: dihapus";;
*) echo "ok $1 $2";;
esac`

const fakeWarp = `case "$1 $2" in
"warp status") printf '{"installed":true,"cli":true,"registered":true,"state":"connected","reason":"","mode":"proxy","mode_raw":"WarpProxy on port 40000","mode_safe":true,"proxy_port":40000,"proxy_alive":true,"sysproxy":{"enabled":false,"services":[{"service":"Wi-Fi","enabled":false,"server":"","port":0,"foreign":false}],"guard":false,"bypass":["*.lab"]},"safe_modes":["proxy","doh","dot"],"proxy_url":"socks5://127.0.0.1:40000","docker_proxy_url":"socks5://host.docker.internal:40000"}';;
"egress status") printf '{"active":"warp","sources":[{"id":"warp","kind":"warp","port":40000,"alive":true,"running":true},{"id":"tor","kind":"tor","port":40010,"alive":true,"running":true,"installed":true,"progress":100}]}';;
"egress test") printf '{"id":"%s","via":"185.22…1.5","direct":"109.12….156","different":true}' "$3";;
"egress servers"|"egress delay") printf '{"id":"%s","pick":"auto","now":"0123456789ab","running":true,"servers":[{"key":"0123456789ab","name":"SG 01","type":"trojan","host":"***.example.com","ms":42,"ok":true,"insecure":"","plain":false,"blocked":false}]}' "$3";;
"tun status") printf '{"installed":true,"state":"off","reason":"","port":0,"strict":false,"answers":true,"left":0,"since":0,"changed":"","source":null,"outdated":false,"loaded":true,"trial":180,"folder":"/Library/MacPanelTun"}';;
"tun setup"|"tun remove") if [ "$line" = "salah" ]; then echo "macpanel: password sudo salah" >&2; exit 3; fi; echo "OK $2, pw=$line";;
"tun trial"|"tun keep"|"tun off") echo "OK: $2";;
"webrtc status") printf '{"browsers":[{"id":"chrome","name":"Google Chrome","can_set":false,"on":null,"why":""}]}';;
"egress edit"|"egress server") echo "OK $2 $3 pw=$line";;
"egress add"|"egress start"|"egress stop"|"egress remove"|"egress use"|"egress pick"|"egress refresh"|"egress install-tool") echo "OK $2 $3 pw=$line";;
"warp app") case "$3" in status) printf '{"apps":[{"id":"scopeweaver","name":"ScopeWeaver","state":"running","supported":true,"available":true,"reason":"","uses_warp":false,"other":false,"value":"","login":false,"reachable":true}]}';; *) echo "OK: $3 $4";; esac;;
"warp ip") printf '{"source":"warp","direct":{"ip":"109.123.*.*","colo":"SIN","warp":"off","error":""},"proxy":{"ip":"104.28.*.*","colo":"SIN","warp":"on","error":""},"hidden":true,"at":1700000000}';;
"firewall install") if [ "$line" = "salah" ]; then echo "macpanel: password sudo salah" >&2; exit 3; fi; echo "OK terpasang";;
"warp install"|"warp uninstall") if [ "$line" = "salah" ]; then echo "macpanel: password sudo salah" >&2; exit 3; fi; echo "OK $2, pw=$line";;
"doh status") printf '{"installed":true,"enabled":false,"provider":"","providers":["cloudflare","quad9","google"],"agent":false,"guard":false,"snippet":false,"upstream_ok":false,"system_ok":false,"services":[{"name":"Wi-Fi","dns":[],"ours":false}]}';;
"docker overview") printf '{"status":{"installed":true,"running":true},"containers":[{"name":"sw-app-1","state":"running","project":"sw","status":"Up"},{"name":"sw-db-1","state":"running","project":"sw","status":"Up"},{"name":"old-1","state":"exited","project":"old","status":"Exited"}],"images":[],"projects":[]}';;
"domain status") printf '{"tld":"lab","old":null,"sites":[{"name":"untung","kind":"managed","hosts":["untung.lab"],"wildcard":false,"cert":true,"cert_ours":true,"system":false}],"other_confs":[],"compose_apps":[],"env_hits":[],"dns":{"conf":true,"ip":"100.64.0.1","tlds":["lab"],"resolver":{"exists":true,"managed_by_tailscale":false}},"panel_origins":["https://panel.lab"],"recommended":["lab","test","internal","home.arpa"]}';;
"domain check") printf '{"tld":"lab","check":{"tld":"%s","ok":true,"level":"ok","code":"recommended"}}' "$3";;
"domain set"|"domain finish"|"domain rollback") if [ "$line" = "salah" ]; then echo "macpanel: password sudo salah" >&2; exit 3; fi; echo "OK: {\"pw\":\"$line\"}";;
"doh test") printf '{"provider":"cloudflare","plain":"182.0.*.*","doh":"104.22.*.*","system":"","intercepted":true,"system_uses_doh":false}';;
"doh on"|"doh off") if [ "$line" = "salah" ]; then echo "macpanel: password sudo salah" >&2; exit 3; fi; echo "OK $2, pw=$line";;
"warp connect") echo "OK: WARP tersambung";;
"warp disconnect") echo "OK: WARP diputus";;
"warp mode") echo "OK: mode";;
"warp sysproxy") echo "OK: proxy sistem";;
*) echo "ok $1 $2";;
esac`

func NewWarpEnv(t *testing.T) *opsEnv {
	o := NewOpsEnv(t, fakeWarp)
	o.App.LongTimeout = 20 * time.Second
	return o
}

func NewFirewallEnv(t *testing.T) *opsEnv {
	o := NewOpsEnv(t, fakeFirewall)
	o.App.LongTimeout = 20 * time.Second
	return o
}

func NewAppsEnv(t *testing.T) *opsEnv {
	o := NewOpsEnv(t, fakeApps)
	o.App.LongTimeout = 20 * time.Second
	return o
}

const NetstatFixture = `Name       Mtu   Network       Address            Ipkts Ierrs     Ibytes    Opkts Oerrs     Obytes  Coll
lo0        16384 <Link#1>                         25768     0    6588285    25768     0    6588285     0
lo0        16384 127           127.0.0.1          25768     -    6588285    25768     -    6588285     -
gif0*      1280  <Link#2>                             0     0          0        0     0          0     0
en0        1500  <Link#7>    02:00:00:00:00:00        0     0          0        0     0          0     0
en1        1500  <Link#16>   02:00:00:00:00:01   115628     0  127070191    55025     0   20695228     0
en1        1500  192.168.1     192.168.1.20      115628     -  127070191    55025     -   20695228     -
utun0      1380  <Link#19>                            0     0          0        4     0        320     0
utun4      1380  <Link#21>                          500     0       9000      700     0       12000     0
utun4      1380  100.64.0.10/ 100.64.0.10       500     -       9000      700     -       12000     -
bridge0    1500  <Link#14>   02:00:00:00:00:00        0     0          0        0     0          0     0
awdl0      1500  <Link#17>   02:00:00:00:00:00       21     0      12303       24     0       3687     0
`

// FakeRunner imitates system commands; it records the program name and refuses the ones that are not expected.
func FakeRunner(t *testing.T, net *string, cpuFail *bool, calls *[]string) system.Runner {
	return func(_ time.Duration, name string, args ...string) (string, error) {
		*calls = append(*calls, name)
		switch name {
		case "/usr/bin/top":
			if *cpuFail {
				return "", errors.New("gagal")
			}
			return "CPU usage: 1.0% user, 1.0% sys, 90.0% idle\nCPU usage: 5.0% user, 5.0% sys, 90.0% idle\n", nil
		case "/usr/bin/vm_stat":
			return "Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages wired down: 100.\nPages purgeable: 50.\nAnonymous pages: 350.\nPages occupied by compressor: 50.\n", nil
		case "/usr/sbin/sysctl":
			if len(args) > 1 && args[1] == "hw.memsize" {
				return "16384000\n", nil
			}
			return "{ 1.00 2.00 3.00 }\n", nil
		case "/usr/sbin/netstat":
			return *net, nil
		}
		t.Fatalf("unexpected program called: %s", name)
		return "", nil
	}
}

func NetText(rx, tx int) string {
	r, x := Itoa(int64(rx)), Itoa(int64(tx))
	return "Name Mtu Network Address Ipkts Ierrs Ibytes Opkts Oerrs Obytes Coll\n" +
		"en1 1500 <Link#16> 02:00:00:00:00:01 1 0 " + r + " 1 0 " + x + " 0\n" +
		"en1 1500 192.168.1 192.168.1.20 1 - " + r + " 1 - " + x + " -\n"
}

const FakeRedis = `case "$1 $2" in
"redis info") printf '{"dbsize":2,"used_memory":"1M","maxmemory":"0B","keyspace":{}}';;
"redis scan") printf '{"keys":[{"key":"a","type":"string","ttl":-1}],"more":false}';;
"redis get") printf '{"key":"k","type":"string","ttl":-1,"size":3,"value":"nilai-rahasia","truncated":false}';;
*) echo "OK";;
esac`

func Sign(secret, body string) string {
	m := hmac.New(sha256.New, []byte(secret))
	m.Write([]byte(body))
	return "sha256=" + hex.EncodeToString(m.Sum(nil))
}

func (o *opsEnv) Hook(site, body, sig, event, delivery, ip string) *httptest.ResponseRecorder {
	r := httptest.NewRequest("POST", "/hook/"+site, strings.NewReader(body))
	r.RemoteAddr = ip + ":4444"
	if sig != "" {
		r.Header.Set("X-Hub-Signature-256", sig)
	}
	if event != "" {
		r.Header.Set("X-GitHub-Event", event)
	}
	if delivery != "" {
		r.Header.Set("X-GitHub-Delivery", delivery)
	}
	w := httptest.NewRecorder()
	deploy.HookHandler(o.App).ServeHTTP(w, r)
	return w
}

func SetupHook(t *testing.T, o *opsEnv) string {
	o.Stepup()
	c, b := o.Post("/api/sites/demo/hook", `{"enabled":true,"branch":"main","steps":["git_pull","composer_install"]}`)
	if c != 200 {
		t.Fatalf("setup: %d %s", c, b)
	}
	var out struct{ Secret string }
	json.Unmarshal([]byte(b), &out)
	if len(out.Secret) != 64 {
		t.Fatalf("the secret should be 64 hex digits: %q", out.Secret)
	}
	return out.Secret
}

func TrustOf(w *httptest.ResponseRecorder) string {
	for _, c := range w.Result().Cookies() {
		if c.Name == store.TrustCookie {
			return c.Value
		}
	}
	return ""
}

const LoginBody = `{"name":"admin","password":"kata-sandi-panjang-123"}`

func (e *env) TrustLogin(trust bool) (cookie, csrf, tok string) {
	w1 := e.Do("POST", "/api/auth/login", LoginBody, "", "", nil)
	c1, cs1 := CookieOf(w1), CsrfOf(w1)
	body := `{"code":"` + e.Code(0) + `","trust":` + map[bool]string{true: "true", false: "false"}[trust] + `}`
	w2 := e.Do("POST", "/api/auth/totp", body, c1, cs1, map[string]string{"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101 Firefox/130.0"})
	if w2.Code != 200 {
		e.t.Fatalf("totp: %d %s", w2.Code, w2.Body)
	}
	return CookieOf(w2), CsrfOf(w2), TrustOf(w2)
}

func (o *opsEnv) Bearer(method, path, body, tok string) (int, string) {
	w := o.Do(method, path, body, "", "", map[string]string{"Authorization": "Bearer " + tok})
	return w.Code, w.Body.String()
}

func (o *opsEnv) MkToken(scope string) (string, int64) {
	o.t.Helper()
	code, body := o.Post("/api/me/tokens", `{"name":"agen `+scope+`","scope":"`+scope+`","days":90}`)
	if code != 200 {
		o.t.Fatalf("create token %s: %d %s", scope, code, body)
	}
	var r struct {
		Token string
		ID    int64
	}
	json.Unmarshal([]byte(body), &r)
	if !strings.HasPrefix(r.Token, store.TokenPrefix) {
		o.t.Fatalf("wrong token format: %q", r.Token)
	}
	return r.Token, r.ID
}

func ItoaTok(n int64) string { b, _ := json.Marshal(n); return string(b) }

const DbFake = `case "$1 $2" in
"db user") printf '{"ok":true,"user":"x","password":"PwAcakDariLab1234567890"}\n';;
"db root-passwd") printf '{"ok":true,"engine":"x"}\n';;
"db passwd") echo "OK: diganti";;
"db versions") printf '{"engine":"pgsql","label":"PostgreSQL","active":"17","versions":[{"version":"16","installed":false,"active":false,"newer":false,"formula":"postgresql@16"},{"version":"17","installed":true,"active":true,"newer":false,"formula":"postgresql@17"},{"version":"18","installed":false,"active":false,"newer":true,"formula":"postgresql@18"},{"version":"18;id","installed":false,"active":false,"newer":true,"formula":"postgresql@18;id"},{"version":"19","installed":false,"active":false,"newer":true,"formula":"postgresql@evil"}],"note":""}';;
"db upgrade") echo "SELESAI";;
*) echo "ok $1 $2";; esac`

func (o *opsEnv) Login2(name, pw string) (cookie, csrf string, code int) {
	w := o.Do("POST", "/api/auth/login", `{"name":"`+name+`","password":"`+pw+`"}`, "", "", nil)
	return CookieOf(w), CsrfOf(w), w.Code
}

func (o *opsEnv) As(cookie, csrf, method, path, body string) (int, string) {
	w := o.Do(method, path, body, cookie, csrf, nil)
	return w.Code, w.Body.String()
}

const fakeP3 = `D=$(dirname "$0")
case "$1 $2" in
"php list") printf '8.2  terpasang=tidak versi=-        fpm_socket=-\n8.3  terpasang=ya    versi=8.3.36   fpm_socket=ada\n8.5  terpasang=ya    versi=8.5.12   fpm_socket=ada\n';;
"runtime list") printf 'go      1.27.4                   ~/.config/mise/config.toml  latest\nnode    22.23.5\nnode    26.13.1                  ~/.config/mise/config.toml  lts\npnpm    12.18.0 (pruned in 23h)\n';;
"update check") printf '{"checked":1,"pins":["mysql@8.4","postgresql@17"],"errors":[],"counts":{},"items":[{"kind":"tool","source":"homebrew","name":"mycli","from":"2.30.4","to":"2.31.0","pinned":false,"major":false,"upgradable":true,"target":"mycli","note":""},{"kind":"service","source":"homebrew","name":"postgresql@17","from":"17.1","to":"17.2","pinned":true,"major":false,"upgradable":true,"target":"postgresql@17","note":"pinned"},{"kind":"service","source":"homebrew","name":"mysql@8.4","from":"8.4.1","to":"9.0.0","pinned":true,"major":true,"upgradable":false,"target":"mysql@8.4","note":"major"},{"kind":"runtime","source":"mise","name":"pnpm","from":"12.18.0","to":"12.21.0","pinned":false,"major":false,"upgradable":true,"target":"mise:pnpm","note":""},{"kind":"lib","source":"homebrew","name":"nss","from":"3.133","to":"3.134","pinned":false,"major":false,"upgradable":false,"target":"nss","note":"bulk"},{"kind":"app","source":"npm","name":"9router","from":"0.5.119","to":"0.5.123","pinned":false,"major":false,"upgradable":true,"target":"npm:9router","note":"restart"}]}\n';;
"laravel detect") printf '{"projects":[{"site":"demo","root":"/x/demo","php":"8.3","laravel":"^11.0","schedule":{"count":2,"task":"","state":"recommended","name":"demo-scheduler","cmd":"php artisan schedule:run","every":"1m"},"queue":{"connection":"sync","users":3,"horizon":false,"workers":[],"state":"sync","name":"demo-queue","cmd":"php artisan queue:work"}}]}';;
"worker list") printf 'NAMA                    STATUS        PID     EXIT  JADWAL/CMD\nqueue-1                 jalan         79674   -     KeepAlive  /opt/homebrew/bin/php artisan queue:work\nqueue-2                 tidak dimuat  -       -     KeepAlive  /opt/homebrew/bin/php artisan queue:work\n';;
"job list") printf 'NAMA                    STATUS        PID     EXIT  JADWAL/CMD\ntick                    terjadwal     -       0     tiap 60s  /opt/homebrew/bin/php tick.php\nharian                  terjadwal     -       -     harian 03:15  /opt/homebrew/bin/php x.php\n';;
"php install") [ -f "$D/fail" ] && { echo "boom"; exit 2; }; [ -f "$D/slow" ] && sleep 30; printf 'START\n' >> "$D/order.log"; sleep 0.3; printf 'END\n' >> "$D/order.log"; echo "ok php install";;
"worker logs"|"job logs") echo "baris log token=RAHASIA123";;
"update plan") [ "$3" = "zz-refused" ] && { echo "macpanel: zz-refused di-pin; tambahkan --allow-pinned" >&2; exit 1; }; printf '{"target":"x","requested":[{"name":"protobuf","from":"36.2","to":"37.0"},{"name":"a;b","from":"1","to":"2"}],"dependents":[{"name":"netdata","from":"2.13.0","to":"2.13.0_1"}],"pinned":[{"name":"mysql@8.4","from":"8.4.13.1","to":"8.4.13.1_1"}],"restart":["mysql@8.4","netdata","$(id)"],"skipped":[{"name":"cryptography","reason":"major","blocked_by":[],"used_by":["mycli"]},{"name":"x","reason":"evil"}],"notes":["pinned-skipped:mysql@8.4","<script>"]}\n';;
"update inventory") printf '{"checked":1,"items":[{"name":"protobuf","version":"37.0","kind":"lib","service":false,"cask":false,"pinned":false,"on_request":false,"used_by":["mysql@8.4","netdata","bad name"],"used_by_count":2,"outdated":false,"latest":"","desc":"Protocol buffers","homepage":"https://protobuf.dev/"},{"name":"mailpit","version":"1.35.0","kind":"app","service":true,"cask":false,"pinned":false,"on_request":true,"used_by":[],"used_by_count":0,"outdated":true,"latest":"1.35.1","desc":"SMTP","homepage":"javascript:alert(1)"},{"name":"x;y","version":"1","kind":"tool"},{"name":"ok","version":"1","kind":"hacker"},{"name":"bat","version":"0.27","kind":"tool","on_request":true,"used_by":[],"removable":true,"block":""},{"name":"bruno","version":"4","kind":"app","cask":true,"removable":true},{"name":"git","version":"2","kind":"tool","removable":true,"protected_reason":"deploy"},{"name":"jq","version":"1","kind":"tool","removable":true,"block":"weird"},{"name":"nginx","version":"1","kind":"app","service":true,"removable":true,"block":"protected","protected_reason":"catalog","app_id":"nginx"},{"name":"gost","version":"3","kind":"app","service":true,"removable":true,"app_id":"../x"}],"autoremove":["oniguruma","a;b","someone/tap/libx"]}\n';;
"pkg remove") case "$*" in *--dry-run*) [ "$3" = "zz-refused" ] && { echo "macpanel: boom" >&2; exit 1; }; printf '{"name":"evil","cask":true,"kind":"tool","version":"0.27.0","eligible":true,"block":"","protected_reason":"","used_by":["a b","fd"],"size_kb":6472,"orphans":[{"name":"oniguruma","size_kb":10},{"name":"x;rm","size_kb":1},{"name":"someone/tap/libx","size_kb":-5}],"brewfile":["brew \\"bat\\"","brew \\"bat\\"; rm -rf /","\\u001b[31mcask \\"x\\""],"keeps_data":false,"command":"brew uninstall --force --zap bat; id","other_kind":false}\n';; *) echo "ok pkg remove";; esac;;
"pkg autoremove") case "$*" in *--dry-run*) printf '{"items":[{"name":"oniguruma","size_kb":10},{"name":"libyaml","size_kb":5,"protected_reason":"ext"},{"name":"a;b","size_kb":1},{"name":"zz","size_kb":1,"protected_reason":"hacker"}],"total_kb":999999,"blocked":[],"affected":["bat","$(id)"],"expect":"abcdef012345","ok":true}\n';; *) echo "ok autoremove";; esac;;
"update auto") [ -f "$D/fail" ] && { echo "macpanel: pembaruan otomatis sedang berjalan; ubah setelah selesai" >&2; exit 1; }; printf '%s\n' '{"enabled":true,"mode":"install","every":"weekly","day":"sun","time":"04:00","now":1,"state":"on","next":9,"waiting":[],"backup_ok":true,"log":"~/x.log"}';;
"update apply") [ "$3" = "zz-partial" ] && { echo "SEBAGIAN BERHASIL"; exit 3; }; [ "$3" = "zz-slow" ] && sleep 2; [ -f "$D/fail" ] && { echo "boom"; exit 2; }; echo "ok $1 $2";;
*) [ -f "$D/slow" ] && sleep 30; [ -f "$D/fail" ] && { echo "boom"; exit 2; }; [ -f "$D/exit3" ] && { echo "tiga"; exit 3; }; echo "ok $1 $2";;
esac`

func NewP3Env(t *testing.T) *opsEnv {
	t.Helper()
	o := NewOpsEnv(t, fakeP3)
	o.App.LongTimeout = 20 * time.Second
	return o
}

// AppOf gets the app out of an environment that was passed as an interface (the type opsEnv is not exported).
func AppOf(v any) *core.App { return v.(*opsEnv).App }

func (o *opsEnv) WaitJob(id int64) store.JobRow {
	o.t.Helper()
	for i := 0; i < 200; i++ {
		if j := o.App.Store.GetJob(id); j != nil && j.Status != "berjalan" && j.Status != "antre" {
			return *j
		}
		time.Sleep(50 * time.Millisecond)
	}
	o.t.Fatalf("job %d did not finish", id)
	return store.JobRow{}
}

func JobID(t *testing.T, body string) int64 {
	t.Helper()
	var m struct{ Job int64 }
	if err := json.Unmarshal([]byte(body), &m); err != nil || m.Job == 0 {
		t.Fatalf("no job id: %s", body)
	}
	return m.Job
}

const FakeDev = `case "$1 $2" in
"ext list") printf '{"version":"8.4","builtin":["curl","mbstring"],"managed":[{"name":"redis","label":"Redis","installed":true,"enabled":true,"loaded":true,"zend":false},{"name":"EVIL<x>","label":"x","installed":false,"enabled":false,"loaded":false,"zend":false}]}';;
"ini get") printf '{"version":"8.4","keys":[{"key":"memory_limit","value":"512M","default":"128M","hint":"h"},{"key":"disable_functions","value":"x","default":"","hint":""}]}';;
"composer status") printf '{"installed":true,"version":"2.11.2","php":"8.5.12","outdated":false,"latest":""}';;
"deploy info") printf '{"site":"tokoku","dir":"/x","php":"8.4","steps":[{"id":"git_pull","label":"Tarik"}],"git":{"branch":"main","commit":"abc msg","dirty":false,"remote":true}}';;
"backup list") printf '{"backups":[{"name":"20261116-180701","at":1,"size":10,"files":["a"],"loc":"internal","available":true,"path":"~/MacPanel/backup/staging/20261116-180701"}],"locations":[{"id":"internal","name":"","kind":"internal","mounted":true,"active":true,"count":1,"fs":"apfs","total":100,"free":50,"writable":true,"weak_perms":false,"found":1}],"active":"internal","offsite":false}';;
"backup loc") case "$3" in list) printf '{"active":"internal","locations":[{"id":"internal","name":"","kind":"internal","mounted":true,"active":true,"count":1,"fs":"apfs","total":100,"free":50,"writable":true,"weak_perms":false,"found":1}],"backups":1}';; *) echo "OK: lokasi";; esac;;
*) echo "ok $1 $2";;
esac`

func NewDevEnv(t *testing.T) *opsEnv {
	o := NewOpsEnv(t, FakeDev)
	o.App.LongTimeout = 20 * time.Second
	return o
}

func (o *opsEnv) Upload(path string, body []byte) *httptest.ResponseRecorder {
	r := httptest.NewRequest("POST", path, bytes.NewReader(body))
	r.RemoteAddr = "100.64.0.20:5555"
	r.Header.Set("Cookie", core.CookieName+"="+o.Cookie)
	r.Header.Set("X-CSRF-Token", o.Csrf)
	r.Header.Set("Origin", "https://panel.lab")
	w := httptest.NewRecorder()
	o.h.ServeHTTP(w, r)
	return w
}

func Ip(n int) *int { return &n }

const fakeCfg = `case "$1 $2" in
"dbcfg get") printf '{"engine":"mysql","keys":[{"key":"max_connections","value":"200","live":"200","hint":"h"},{"key":"skip-grant-tables","value":"1","live":"","hint":""}]}';;
"ini get") printf '{"version":"8.4","keys":[{"key":"pm.max_children","value":"8","default":"","hint":"h","group":"fpm"},{"key":"disable_functions","value":"","default":"","hint":"","group":"php"}]}';;
*) echo "ok $1 $2";;
esac`

func NewCfgEnv(t *testing.T) *opsEnv {
	o := NewOpsEnv(t, fakeCfg)
	o.App.LongTimeout = 20 * time.Second
	return o
}

func ExtrasEnv(t *testing.T) *opsEnv {
	o := NewSiteEnv(t)
	o.App.TLD = "lab"
	return o
}

func (o *opsEnv) Settings(name, model string) (int, string) {
	return o.Post("/api/sites/"+name+"/settings", model)
}

func WithExtra(m, extra string) string { return strings.TrimSuffix(m, "}") + "," + extra + "}" }

const fakeDB8 = `case "$1 $2" in
"db users") printf '{"users":[{"user":"tokoku","host":"127.0.0.1"}],"cred":true,"rotated":1}';;
"db creds") printf '{"DB_HOST":"127.0.0.1","DB_PASSWORD":"s3cr3t-pw","DB_USERNAME":"tokoku"}';;
"backup config") case "$3" in get) printf '{"time":"02:30","keep":7}';; *) echo "OK set";; esac;;
"backup ls") if [ "$3" = "20250101-000000" ]; then echo "macpanel: arsip tidak ada (disk lokasinya mungkin sedang tidak terpasang)" >&2; exit 1; fi; if [ "$3" = "20250102-000000" ]; then printf '{"prefix":"","entries":null,"truncated":false,"missing":true,"archive":{}}'; exit 0; fi; printf '{"prefix":"","entries":[{"name":"Developer","dir":true,"size":30,"mtime":5,"ok":true}],"truncated":false,"missing":false,"archive":{"name":"20261117-023004","part":"developer","file":"developer.tar.gz","path":"~/MacPanel/backup/staging/20261117-023004/developer.tar.gz","loc":"internal","disk":"","size":10,"at":1,"files":3,"bytes":30}}';;
*) echo "ok $1 $2";;
esac`

func NewDB8Env(t *testing.T) *opsEnv {
	o := NewOpsEnv(t, fakeDB8)
	o.App.LongTimeout = 20 * time.Second
	return o
}

const FakeSys = `case "$1 $2" in
"clean last") printf '{"at":1700000000,"rows":[{"id":"go-build","label":"Cache build Go","tier":"safe","bytes":1000,"complete":true,"why":"x","cost":"y","paths":["~/a"]}],"safe_bytes":1000,"careful_bytes":0,"disk_free":5}';;
"clean run") printf '{"dry_run":true,"items":[],"skipped":[],"bytes":0}';;
"clean history") printf '{"runs":2,"total_freed":3000,"entries":[{"at":1700000100,"ids":["go-build"],"bytes":2000,"items":[{"id":"go-build","bytes":2000,"error":""}],"skipped":[]},{"at":1700000000,"ids":["npm-cache"],"bytes":1000,"items":[{"id":"npm-cache","bytes":1000,"error":""}],"skipped":[]}]}';;
"clean apps") case "$3" in last) printf 'null';; scan) printf '{"at":1700000000,"rows":[],"total":0,"procs_ok":true}';; *) printf '{"dry_run":false,"items":[],"skipped":[],"bytes":0}';; esac;;
"clean agents") case "$3" in scan) printf '{"at":1700000000,"rows":[{"id":"la:0123456789ab","label":"old.thing","file":"old.thing.plist","program":"/x/y","state":"orphan"}],"total":3,"unreadable":false}';; *) printf '{"dry_run":false,"items":[],"skipped":[],"bytes":0}';; esac;;
"clean optimize") case "$3" in scan) printf '{"at":1700000000,"tasks":[{"id":"op:saved-state","bytes":200,"count":1,"skipped":0,"procs_ok":true,"days":30},{"id":"op:ql-cache","bytes":0,"count":0,"skipped":0,"procs_ok":true,"days":0}]}';; *) printf '{"dry_run":false,"items":[],"skipped":[],"bytes":0}';; esac;;
"clean purge") case "$3" in last) printf 'null';; scan) printf '{"at":1700000000,"rows":[{"id":"pg:0123456789ab","project":"~/old","kind":"node","bytes":9000,"idle_days":60,"state":"ok"}],"total":9000,"ok_total":9000,"dirs":3,"unreadable":[],"complete":true,"truncated":false,"procs_ok":true,"nginx_ok":true,"days":30}';; run) printf '{"dry_run":false,"items":[],"skipped":[],"bytes":0}';; esac;;
"clean large") case "$3" in last) printf 'null';; scan) printf '{"at":1700000000,"rows":[{"path":"~/Movies/film.mov","bytes":9000000000,"age_days":400}],"total":9000000000,"dirs":10,"unreadable":[],"complete":true,"truncated":false}';; esac;;
"clean installers") case "$3" in scan) printf '{"at":1700000000,"rows":[{"id":"in:0123456789ab","name":"app.dmg","where":"Downloads","bytes":5000,"age_days":40}],"total":5000,"unreadable":[],"truncated":false}';; trash) printf '{"dry_run":false,"items":[],"skipped":[],"bytes":0}';; esac;;
"clean whitelist") printf '{"ids":["go-build"]}';;
"clean scan") printf '{"rows":[]}';;
"tailscale status") printf '{"formula":true,"daemon_plist":true,"tailnet":{"state":"Hacked","self_online":true,"peers":2,"peers_online":1,"health":["a","b","c","d"],"ip":"100.64.0.10","name":"mesin.ts.net","version":"1.9"},"error":null}';;
"mem top") printf '{"mem":{"total_mb":16384},"groups":[],"suggestions":[]}';;
"sys procs") printf '{"procs":[{"pid":123,"name":"node","cpu":1.5,"killable":true}],"total":1}';;
"sys security") printf '{"firewall":"on","ports":[]}';;
"sys volumes") printf '{"volumes":[{"name":"Macintosh HD","mount":"/System/Volumes/Data","device":"/dev/disk3s5","fs":"apfs","kind":"internal","bus":"Apple Fabric","ssd":true,"removable":false,"readonly":false,"total":245,"free":95,"used":150},{"name":"HDD - RA","mount":"/Volumes/HDD - RA","device":"/dev/disk8s1","fs":"exfat","kind":"external","bus":"USB","ssd":false,"removable":true,"readonly":false,"total":500,"free":434,"used":66}]}';;
"sys stats") printf '{"exists":true,"requests":3}';;
*) echo "ok $1 $2";;
esac`

// opsEnv: a signed-in env + a fake `lab` that records argv and stdin, a temporary HOME and site folder.
type opsEnv struct {
	*env
	log    string
	Cookie string
	Csrf   string
	Home   string
}

func NewOpsEnv(t *testing.T, fakeBody string) *opsEnv {
	t.Helper()
	e := NewEnv(t)
	home, _ := filepath.EvalSymlinks(t.TempDir()) // macOS: /var -> /private/var
	os.MkdirAll(filepath.Join(home, "Developer/proj/public"), 0o755)
	os.MkdirAll(filepath.Join(home, "sites"), 0o755)
	os.MkdirAll(filepath.Join(home, "outside"), 0o755)
	os.Symlink(filepath.Join(home, "outside"), filepath.Join(home, "Developer/escape"))
	log := filepath.Join(home, "calls.log")
	if fakeBody == "" {
		fakeBody = `case "$1 $2" in
"site list") printf 'db.lab\nhome.lab\n';;
"db sizes") printf '{"mariadb":{},"mysql":{"untung_demo":2048,"Bad Name":5,"neg":-1},"pgsql":{"dev":7000000,"proj":123},"zzz":{"x":1}}';;
"db list") printf 'MySQL:\n  (kosong)\nPostgreSQL:\n  dev\n  proj\n';;
*) echo "ok $1 $2";; esac`
	}
	_, here, _, _ := runtime.Caller(0)
	o := &opsEnv{env: e, log: log, Home: home}
	o.fake(fakeBody)
	e.App.LabBin, e.App.Home, e.App.SitesDir = filepath.Join(filepath.Dir(here), "testdata/lab"), home, filepath.Join(home, "sites")
	e.App.ApacheDir = filepath.Join(home, "apache", "sites")
	e.App.Root, e.App.Wwwroot = home, filepath.Join(home, "Developer")
	e.App.NginxDir, e.App.CertDir = filepath.Join(home, "nginx"), filepath.Join(home, "certs") // tests must not write to the config of the machine
	e.App.LogDir, e.App.ErrLog = filepath.Join(home, "logs"), filepath.Join(home, "error.log")
	e.App.Timeout = 5 * time.Second
	e.App.ProbeAddr = "" // tests must not touch the network
	os.WriteFile(filepath.Join(home, "sites/demo.conf"), []byte("server {\n    root "+home+"/Developer/proj/public;\n    fastcgi_pass unix:/opt/homebrew/var/run/php-fpm-dev-8.4.sock;\n}"), 0o644)
	os.WriteFile(filepath.Join(home, "sites/api.conf"), []byte("server { location / { proxy_pass http://127.0.0.1:3000; } }"), 0o644)
	os.WriteFile(filepath.Join(home, "sites/home.conf"), []byte("server {\n    root /x;\n}"), 0o644)
	o.Cookie, o.Csrf, _ = e.Login(e.Code(0))
	return o
}

// fake makes this the answers of the fake `lab`, which records how it is called.
func (o *opsEnv) fake(body string) {
	o.SetLab("#!/bin/sh\nprintf 'CALL:' >> " + o.log + "\nfor a in \"$@\"; do printf '[%s]' \"$a\" >> " + o.log + "; done\nread -r line; printf ' STDIN=[%s]\\n' \"$line\" >> " + o.log + "\n" + body + "\n")
}

// SetLab replaces the content of this test's fake `lab` (an sh script). Do not write to App.LabBin: that is the shared launcher (testdata/lab).
func (o *opsEnv) SetLab(script string) {
	o.t.Helper()
	if err := os.WriteFile(filepath.Join(o.Home, "lab.sh"), []byte(script), 0o600); err != nil {
		o.t.Fatal(err)
	}
}

func (o *opsEnv) Post(path, body string) (int, string) {
	w := o.Do("POST", path, body, o.Cookie, o.Csrf, nil)
	return w.Code, w.Body.String()
}

func (o *opsEnv) GetJSON(path string) (int, string) {
	w := o.Do("GET", path, "", o.Cookie, "", nil)
	return w.Code, w.Body.String()
}

func (o *opsEnv) Calls() string { b, _ := os.ReadFile(o.log); return string(b) }

func (o *opsEnv) Stepup() {
	if w := o.Do("POST", "/api/auth/stepup", `{"password":"kata-sandi-panjang-123"}`, o.Cookie, o.Csrf, nil); w.Code != 200 {
		o.t.Fatalf("stepup: %d", w.Code)
	}
}

var ParamRE = regexp.MustCompile(`\{[a-z]+\}`)

var TestKey = bytes.Repeat([]byte{7}, 32)

type env struct {
	t      *testing.T
	App    *core.App
	h      http.Handler
	Secret []byte
	clock  atomic.Int64 // fake clock, UnixNano; see Now
	Codes  []string
	Dbp    string
}

// Now, SetNow, Advance: the fake clock of the panel. Background jobs read it too, so it must not be a plain field (data race).
func (e *env) Now() time.Time          { return time.Unix(0, e.clock.Load()) }
func (e *env) SetNow(t time.Time)      { e.clock.Store(t.UnixNano()) }
func (e *env) Advance(d time.Duration) { e.clock.Add(int64(d)) }

// adminHash: the test admin password with cheap argon2id. The parameters are stored in the hash, so a test sign-in still goes through the real VerifyPassword.
var adminHash = func() string {
	salt, enc := []byte("garam-untuk-tes!"), base64.RawStdEncoding.EncodeToString
	return "$argon2id$v=19$m=64,t=1,p=1$" + enc(salt) + "$" + enc(argon2.IDKey([]byte("kata-sandi-panjang-123"), salt, 1, 64, 1, 32))
}()

func NewEnv(t *testing.T) *env {
	t.Helper()
	dbp := filepath.Join(t.TempDir(), "p.db")
	st, err := store.OpenStore(dbp)
	if err != nil {
		t.Fatal(err)
	}
	e := &env{t: t, Dbp: dbp}
	e.SetNow(time.Unix(1_800_000_000, 0))
	e.App = server.NewApp(st, TestKey, core.Config{Origins: []string{"https://panel.lab"}})
	e.App.Now = e.Now
	e.h = server.Handler(e.App)
	e.Secret = crypto.NewTOTPSecret()
	enc, _ := crypto.Seal(TestKey, e.Secret)
	e.Codes = crypto.NewRecoveryCodes(3)
	hs := []string{}
	for _, c := range e.Codes {
		hs = append(hs, crypto.Sha256hex(c))
	}
	if err := st.CreateUser("admin", adminHash, enc, hs); err != nil {
		t.Fatal(err)
	}
	return e
}

func (e *env) Do(method, path, body, cookie, csrf string, hdr map[string]string) *httptest.ResponseRecorder {
	r := httptest.NewRequest(method, path, strings.NewReader(body))
	r.RemoteAddr = "100.64.0.20:5555"
	if cookie != "" {
		r.Header.Set("Cookie", core.CookieName+"="+cookie)
	}
	if csrf != "" {
		r.Header.Set("X-CSRF-Token", csrf)
	}
	r.Header.Set("Origin", "https://panel.lab")
	for k, v := range hdr {
		if v == "" {
			r.Header.Del(k)
		} else {
			r.Header.Set(k, v)
		}
	}
	w := httptest.NewRecorder()
	e.h.ServeHTTP(w, r)
	return w
}

func CookieOf(w *httptest.ResponseRecorder) string {
	for _, c := range w.Result().Cookies() {
		if c.Name == core.CookieName {
			return c.Value
		}
	}
	return ""
}

func CsrfOf(w *httptest.ResponseRecorder) string {
	var m map[string]any
	json.Unmarshal(w.Body.Bytes(), &m)
	s, _ := m["csrf"].(string)
	return s
}

func (e *env) Code(offset int) string {
	return crypto.TotpAt(e.Secret, e.Now().Unix()/30+int64(offset))
}

func (e *env) Login(code string) (cookie, csrf string, w *httptest.ResponseRecorder) {
	w1 := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"kata-sandi-panjang-123"}`, "", "", nil)
	if w1.Code != 200 {
		e.t.Fatalf("login password: %d %s", w1.Code, w1.Body)
	}
	c1, cs1 := CookieOf(w1), CsrfOf(w1)
	w2 := e.Do("POST", "/api/auth/totp", `{"code":"`+code+`"}`, c1, cs1, nil)
	if w2.Code != 200 {
		return "", "", w2
	}
	return CookieOf(w2), CsrfOf(w2), w2
}

func MustUserEnc(e *env) []byte { return e.App.Store.GetUser("admin").TOTPEnc }

func JsonQuote(s string) string { b, _ := json.Marshal(s); return string(b) }

func Itoa(n int64) string { return strconv.FormatInt(n, 10) }

func decodeJSONString(s string, v any) error {
	d := json.NewDecoder(strings.NewReader(s))
	d.DisallowUnknownFields()
	return d.Decode(v)
}

func RealGet(t *testing.T, dialIP, host, path string) (int, string, string) {
	t.Helper()
	tr := &http.Transport{TLSClientConfig: &tls.Config{InsecureSkipVerify: true, ServerName: host},
		DialContext: func(ctx context.Context, n, a string) (net.Conn, error) {
			return (&net.Dialer{Timeout: 4 * time.Second}).DialContext(ctx, "tcp", dialIP+":443")
		}}
	c := &http.Client{Transport: tr, Timeout: 6 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	req, _ := http.NewRequest("GET", "https://"+host+path, nil)
	resp, err := c.Do(req)
	if err != nil {
		return -1, "", err.Error()
	}
	defer resp.Body.Close()
	b, _ := io.ReadAll(resp.Body)
	return resp.StatusCode, string(b), resp.Header.Get("Location")
}

const fakeNginx = `D=$(dirname "$0")
case "$1 $2" in
"nginx test") [ -f "$D/fail_test" ] && { echo "nginx: [emerg] direktif salah"; exit 1; }; echo "test ok";;
"public status") printf '{"installed":true,"ttl_default":120,"ttl_min":5,"ttl_max":1440,"tunnels":[{"site":"demo","active":true,"url":"https://abc-def.trycloudflare.com","started":1,"expires":2,"seconds_left":60},{"site":"api","active":true,"url":"https://evil.example.com","started":1,"expires":2,"seconds_left":60}]}';;
"php status") printf '{"default":"8.3","installed":["8.2","8.3","8.4","8.5"],"shims":["php","php8.3"],"shell_ready":true,"brew_linked":"8.5","sites":[{"site":"demo","version":"8.3","root":"/x"},{"site":"api","version":null,"root":"/y"},{"site":"jahat","version":"8.4;id","root":"/z"},{"site":"BAD NAME","version":"8.4","root":"/q"}]}';;
"nginx reload") [ -f "$D/fail_reload" ] && { echo "reload gagal"; exit 1; }; echo "reload ok";;
*) echo "ok $1 $2";;
esac`

// NewSiteEnv: opsEnv + temporary nginx/cert/log directories and sites that can be edited.
func NewSiteEnv(t *testing.T) *opsEnv {
	t.Helper()
	o := NewOpsEnv(t, fakeNginx)
	o.App.NginxDir = filepath.Join(o.Home, "nginx")
	o.App.CertDir = filepath.Join(o.Home, "certs")
	o.App.LogDir = filepath.Join(o.Home, "logs")
	o.App.ErrLog = filepath.Join(o.Home, "error.log")
	os.MkdirAll(o.App.CertDir, 0o755)
	return o
}

func (o *opsEnv) SiteConf(name string) string {
	b, _ := os.ReadFile(filepath.Join(o.Home, "sites", name+".conf"))
	return string(b)
}

func (o *opsEnv) Public() string { return filepath.Join(o.Home, "Developer/proj/public") }

func (o *opsEnv) GoodModel(mode string) string {
	switch mode {
	case "php":
		return `{"mode":"php","target":"` + o.Public() + `","php":"8.4","preset":"laravel","max_body_mb":64,"read_timeout_s":120,"force_https":true,"gzip":true}`
	case "statis":
		return `{"mode":"statis","target":"` + o.Public() + `","preset":"spa","max_body_mb":10,"read_timeout_s":60,"force_https":true,"gzip":false}`
	}
	return `{"mode":"proxy","target":"3001","max_body_mb":10,"read_timeout_s":60,"force_https":true,"gzip":false}`
}

func JsonStrict(s string, v any) error {
	return decodeJSONString(s, v)
}

// Base returns a valid config that is then broken in one way per case.
func (o *opsEnv) Base() string {
	return "server {\n    listen 80;\n    server_name toko.lab;\n    include " + o.App.NginxDir + "/snippets/tailnet_only.conf;\n    return 301 https://$host$request_uri;\n}\nserver {\n    listen 443 ssl;\n    server_name toko.lab;\n    include " + o.App.NginxDir + "/snippets/tailnet_only.conf;\n    ssl_certificate " + o.App.CertDir + "/toko.lab.pem;\n    ssl_certificate_key " + o.App.CertDir + "/toko.lab-key.pem;\n    root " + o.Public() + ";\n    location / { try_files $uri =404; }\n}\n"
}

func (o *opsEnv) RawEdit(name, content string) (int, string) {
	cur := o.SiteConf(name)
	return o.Post("/api/sites/"+name+"/config", `{"sha":"`+crypto.Sha256hex(cur)+`","content":`+JsonQuote(content)+`}`)
}

func WriteCert(t *testing.T, dir, host string, notAfter time.Time) {
	t.Helper()
	k, _ := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	tpl := &x509.Certificate{SerialNumber: big.NewInt(1), Subject: pkix.Name{CommonName: host}, DNSNames: []string{host},
		NotBefore: notAfter.Add(-24 * time.Hour), NotAfter: notAfter, Issuer: pkix.Name{CommonName: "mkcert uji"}}
	der, _ := x509.CreateCertificate(rand.Reader, tpl, tpl, &k.PublicKey, k)
	os.WriteFile(filepath.Join(dir, host+".pem"), pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der}), 0o644)
}

func NewUIEnv(t *testing.T) (*core.App, string) {
	t.Helper()
	dir := t.TempDir()
	os.MkdirAll(filepath.Join(dir, "assets"), 0o755)
	os.WriteFile(filepath.Join(dir, "index.html"), []byte("<!doctype html><title>x</title>"), 0o644)
	os.WriteFile(filepath.Join(dir, "theme.js"), []byte("1"), 0o644)
	os.WriteFile(filepath.Join(dir, "manifest.webmanifest"), []byte("{}"), 0o644)
	os.WriteFile(filepath.Join(dir, "icon-180.png"), []byte("png"), 0o644)
	os.WriteFile(filepath.Join(dir, "assets", "app-abc123.js"), []byte("console.log(1)"), 0o644)
	os.WriteFile(filepath.Join(dir, "assets", "f.woff2"), []byte("wOF2"), 0o644)
	os.WriteFile(filepath.Join(dir, ".env"), []byte("RAHASIA"), 0o644)
	os.WriteFile(filepath.Join(dir, "rahasia.txt"), []byte("RAHASIA"), 0o644)
	os.WriteFile(filepath.Join(dir, "assets", ".hidden"), []byte("RAHASIA"), 0o644)
	o := NewOpsEnv(t, "echo ok")
	o.App.UIDir = dir
	return o.App, dir
}

func Get(a *core.App, path string) *httptest.ResponseRecorder {
	rec := httptest.NewRecorder()
	server.Handler(a).ServeHTTP(rec, httptest.NewRequest("GET", path, nil))
	return rec
}

func JsonStr(s string) string {
	b, _ := json.Marshal(s)
	return string(b)
}
