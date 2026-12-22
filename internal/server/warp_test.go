package server_test

import (
	"encoding/json"
	"os"
	"reflect"
	"strings"
	"testing"

	"github.com/roqianjas/macpanel/internal/core"
	"github.com/roqianjas/macpanel/internal/testenv"
	"github.com/roqianjas/macpanel/internal/warp"
)

func TestWarpStatusPassesThroughAndIsReadable(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	c, b := o.GetJSON("/api/warp")
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	var r struct {
		State     string `json:"state"`
		Mode      string `json:"mode"`
		ModeSafe  bool   `json:"mode_safe"`
		DockerURL string `json:"docker_proxy_url"`
	}
	if err := json.Unmarshal([]byte(b), &r); err != nil || r.State != "connected" || r.Mode != "proxy" || !r.ModeSafe || r.DockerURL == "" {
		t.Fatalf("status tidak lengkap: %s (%v)", b, err)
	}
}

// Dua lapis: daftar mode aman di panel harus sama dengan yang ditegakkan lab (cli/labcli/warp.py SAFE_MODES).
func TestWarpSafeModesMatchLab(t *testing.T) {
	if !reflect.DeepEqual(warp.SafeModes, []string{"proxy", "doh", "dot"}) {
		t.Fatalf("SafeModes berubah tanpa disengaja: %v", warp.SafeModes)
	}
}

func TestWarpFullTunnelModesNeverReachLab(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	before := o.Calls()
	for _, m := range []string{"warp", "warp+doh", "warp+dot", "tunnel_only", "", "PROXY", "proxy;id", "../x", " proxy"} {
		body, _ := json.Marshal(map[string]string{"mode": m})
		if c, _ := o.Post("/api/warp/mode", string(body)); c != 400 {
			t.Errorf("mode %q harus 400, dapat %d", m, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("mode berbahaya tidak boleh sampai ke lab: %s", o.Calls())
	}
}

func TestWarpModeNeedsStepUpThenMapsToLab(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	before := o.Calls()
	if c, _ := o.Post("/api/warp/mode", `{"mode":"proxy"}`); c == 200 || o.Calls() != before {
		t.Fatalf("tanpa step-up harus ditolak: %d", c)
	}
	o.Stepup()
	for _, m := range []string{"proxy", "doh", "dot"} {
		if c, b := o.Post("/api/warp/mode", `{"mode":"`+m+`"}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[warp][mode]["+m+"]") {
			t.Fatalf("%s: %d %s %s", m, c, b, o.Calls())
		}
	}
}

func TestWarpSysProxyNeedsStepUpAndMapsOnOff(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	before := o.Calls()
	if c, _ := o.Post("/api/warp/sysproxy", `{"enabled":true}`); c == 200 || o.Calls() != before {
		t.Fatalf("tanpa step-up harus ditolak: %d", c)
	}
	o.Stepup()
	if c, _ := o.Post("/api/warp/sysproxy", `{"enabled":true}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[warp][sysproxy][on]") {
		t.Fatalf("on: %s", o.Calls())
	}
	if c, _ := o.Post("/api/warp/sysproxy", `{"enabled":false}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[warp][sysproxy][off]") {
		t.Fatalf("off: %s", o.Calls())
	}
	for _, bad := range []string{`{}`, `{"enabled":"yes"}`, `{"enabled":true,"x":1}`, `nope`} {
		if c, _ := o.Post("/api/warp/sysproxy", bad); c == 200 && bad != `{}` {
			t.Errorf("masukan salah harus ditolak: %s", bad)
		}
	}
}

func TestWarpConnectDisconnectAndIPCheck(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	if c, _ := o.Post("/api/warp/connect", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[warp][connect]") {
		t.Fatalf("connect: %s", o.Calls())
	}
	if c, _ := o.Post("/api/warp/disconnect", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[warp][disconnect]") {
		t.Fatalf("disconnect: %s", o.Calls())
	}
	c, b := o.Post("/api/warp/ip", `{}`)
	if c != 200 || !strings.Contains(b, `"hidden":true`) || !strings.Contains(b, "109.123.*.*") {
		t.Fatalf("ip: %d %s", c, b)
	}
	if c, _ := o.Post("/api/warp/connect", `{"x":1}`); c != 400 {
		t.Fatal("body asing harus ditolak")
	}
}

func TestWarpInstallUninstallNeedStepUpAndSaneInput(t *testing.T) {
	for _, ep := range []string{"install", "uninstall"} {
		o := testenv.NewWarpEnv(t)
		resetSudoLimiter()
		before := o.Calls()
		if c, _ := o.Post("/api/warp/"+ep, `{"password":"rahasia"}`); c == 200 || o.Calls() != before {
			t.Fatalf("%s tanpa step-up harus ditolak: %d", ep, c)
		}
		o.Stepup()
		for _, body := range []string{`{}`, `{"password":""}`, `{"password":"a\nb"}`, `{"password":"` + strings.Repeat("x", 257) + `"}`, `{"password":"x","extra":1}`, `nope`} {
			if c, _ := o.Post("/api/warp/"+ep, body); c != 400 {
				t.Errorf("%s harus 400: %.40s -> %d", ep, body, c)
			}
		}
		if strings.Contains(o.Calls(), "["+ep+"]") {
			t.Fatalf("lab terpanggil oleh masukan tak sah: %s", o.Calls())
		}
	}
}

func TestWarpPasswordGoesViaStdinOnlyAndIsRedacted(t *testing.T) {
	for _, ep := range []string{"install", "uninstall"} {
		resetSudoLimiter()
		o := testenv.NewWarpEnv(t)
		o.Stepup()
		c, b := o.Post("/api/warp/"+ep, `{"password":"Sandi-Rahasia-123"}`)
		if c != 200 {
			t.Fatalf("%s: %d %s", ep, c, b)
		}
		if !strings.Contains(o.Calls(), "CALL:[warp]["+ep+"][--password-stdin]") {
			t.Fatalf("argumen salah: %s", o.Calls())
		}
		if strings.Contains(strings.SplitN(o.Calls(), " STDIN=", 2)[0], "Sandi-Rahasia-123") {
			t.Fatal("password tidak boleh ada di argumen proses")
		}
		if strings.Contains(b, "Sandi-Rahasia-123") || !strings.Contains(b, "[disembunyikan]") {
			t.Fatalf("password harus disamarkan dari jawaban: %s", b)
		}
	}
}

// Satu anggaran percobaan dipakai bersama dengan helper firewall: menebak lewat fitur lain tidak menambah jatah.
func TestWarpWrongPasswordLockoutIsSharedWithFirewallInstall(t *testing.T) {
	resetSudoLimiter()
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	for i := 0; i < 3; i++ {
		if c, _ := o.Post("/api/warp/install", `{"password":"salah"}`); c != 403 {
			t.Fatalf("percobaan %d: harus 403, dapat %d", i+1, c)
		}
	}
	for i := 0; i < 2; i++ {
		if c, _ := o.Post("/api/firewall/install", `{"password":"salah"}`); c != 403 {
			t.Fatalf("firewall percobaan %d: harus 403, dapat %d", i+1, c)
		}
	}
	n := strings.Count(o.Calls(), "--password-stdin")
	if c, _ := o.Post("/api/warp/uninstall", `{"password":"Sandi-Benar"}`); c != 429 {
		t.Fatalf("setelah 5 salah gabungan harus 429, dapat %d", c)
	}
	if strings.Count(o.Calls(), "--password-stdin") != n {
		t.Fatal("saat dikunci, password tidak boleh diteruskan ke sudo")
	}
	resetSudoLimiter()
	if c, _ := o.Post("/api/warp/uninstall", `{"password":"Sandi-Benar"}`); c != 200 {
		t.Fatalf("setelah jendela berlalu harus bisa lagi: %d", c)
	}
}

func resetSudoLimiter() { core.SudoPass.ResetAll() }

func TestWarpAppsStatusPassesThrough(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	c, b := o.GetJSON("/api/warp/apps")
	if c != 200 || !strings.Contains(b, `"id":"scopeweaver"`) || !strings.Contains(b, `"reachable":true`) {
		t.Fatalf("%d %s", c, b)
	}
}

func TestWarpSetAppNeedsStepUpValidIdAndMapsToLab(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	before := o.Calls()
	if c, _ := o.Post("/api/warp/apps", `{"id":"scopeweaver","enabled":true}`); c == 200 || o.Calls() != before {
		t.Fatalf("tanpa step-up harus ditolak: %d", c)
	}
	o.Stepup()
	for _, id := range []string{"", "Scope", "a b", "../x", "x;id", "-x", strings.Repeat("a", 62), "Zz_ext", "zz ext", "zz.ext"} {
		body, _ := json.Marshal(map[string]any{"id": id, "enabled": true})
		if c, _ := o.Post("/api/warp/apps", string(body)); c != 400 {
			t.Errorf("id %q harus 400, dapat %d", id, c)
		}
	}
	if strings.Contains(o.Calls(), "[app]") {
		t.Fatalf("id tak sah tidak boleh sampai ke lab: %s", o.Calls())
	}
	// nama proyek compose yang sah (garis bawah, di luar aturan nama situs) harus lolos
	if c, _ := o.Post("/api/warp/apps", `{"id":"my_project-2","enabled":true}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[warp][app][on][my_project-2]") {
		t.Fatalf("nama proyek compose sah ditolak: %s", o.Calls())
	}
	if c, _ := o.Post("/api/warp/apps", `{"id":"scopeweaver","enabled":true}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[warp][app][on][scopeweaver]") {
		t.Fatalf("on: %s", o.Calls())
	}
	if c, _ := o.Post("/api/warp/apps", `{"id":"scopeweaver","enabled":false}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[warp][app][off][scopeweaver]") {
		t.Fatalf("off: %s", o.Calls())
	}
}

func TestEgressStatusPassesThrough(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	c, b := o.GetJSON("/api/egress")
	if c != 200 || !strings.Contains(b, `"active":"warp"`) || !strings.Contains(b, `"id":"tor"`) {
		t.Fatalf("%d %s", c, b)
	}
}

func TestEgressStatusKeepsNothingChosenAsNull(t *testing.T) {
	o := testenv.NewOpsEnv(t, `printf '{"active":null,"sources":[],"pending":[]}'`)
	if c, b := o.GetJSON("/api/egress"); c != 200 || !strings.Contains(b, `"active":null`) {
		t.Fatalf("tidak ada yang dipilih harus sampai sebagai null: %d %s", c, b)
	}
}

func TestAppsProbeCanBeSkipped(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.GetJSON("/api/warp/apps?probe=0")
	if !strings.Contains(o.Calls(), "CALL:[warp][app][status][--no-probe]") {
		t.Fatalf("probe=0 harus melewati uji container: %s", o.Calls())
	}
}

func TestEgressRemoveRefusalReachesTheUser(t *testing.T) {
	o := testenv.NewOpsEnv(t, `echo "lab: proxy sistem masih menyala lewat koneksi ini; matikan proxy sistem dulu, baru hapus koneksinya" >&2; exit 2`)
	o.Stepup()
	if c, b := o.Post("/api/egress/tor/remove", `{}`); c == 200 || !strings.Contains(b, "matikan proxy sistem dulu") {
		t.Fatalf("alasan penolakan harus sampai ke pengguna: %d %s", c, b)
	}
}

func TestEgressMutationsNeedStepUp(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	before := o.Calls()
	for _, tc := range [][2]string{{"/api/egress/sources", `{"kind":"tor"}`}, {"/api/egress/tor/start", `{}`}, {"/api/egress/tor/use", `{}`}, {"/api/egress/tor/remove", `{}`}, {"/api/egress/install-tool", `{"kind":"tor"}`}} {
		if c, _ := o.Post(tc[0], tc[1]); c == 200 {
			t.Errorf("%s tanpa step-up harus ditolak", tc[0])
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil tanpa step-up: %s", o.Calls())
	}
}

func TestEgressActionValidatesIdAndAction(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	for _, p := range []string{"/api/egress/Tor/start", "/api/egress/a/start", "/api/egress/tor/format", "/api/egress/tor;id/start", "/api/egress/..%2fx/start", "/api/egress/warp/start", "/api/egress/warp/stop", "/api/egress/warp/remove"} {
		if c, _ := o.Post(p, `{}`); c == 200 {
			t.Errorf("%s harus ditolak", p)
		}
	}
	if strings.Contains(o.Calls(), "[egress]") {
		t.Fatalf("masukan tak sah sampai ke lab: %s", o.Calls())
	}
	for _, p := range []string{"/api/egress/tor/start", "/api/egress/tor/stop", "/api/egress/warp/use", "/api/egress/tor/use", "/api/egress/tor/remove"} {
		if c, b := o.Post(p, `{}`); c != 200 {
			t.Errorf("%s: %d %s", p, c, b)
		}
	}
	if c, b := o.Post("/api/egress/tor/test", `{}`); c != 200 || !strings.Contains(b, `"different":true`) {
		t.Errorf("test: %d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[egress][use][warp]") {
		t.Fatalf("use warp harus sampai ke lab: %s", o.Calls())
	}
}

func TestEgressAddValidatesEveryField(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	fp := "SHA256:" + strings.Repeat("A", 43)
	bad := []string{
		`{"kind":"wireguard"}`, `{"kind":"tor","id":"Bad Id"}`, `{"kind":"tor","id":"x"}`,
		`{"kind":"ssh","host":"vps.example","user":"u","key":"/opt/keys/.ssh/k","fingerprint":"SHA256:short"}`,
		`{"kind":"ssh","host":"bad host","user":"u","key":"/opt/keys/.ssh/k","fingerprint":"` + fp + `"}`,
		`{"kind":"ssh","host":"vps.example","user":"u;id","key":"/opt/keys/.ssh/k","fingerprint":"` + fp + `"}`,
		`{"kind":"ssh","host":"vps.example","user":"u","key":"/opt/keys/../../etc/k","fingerprint":"` + fp + `"}`,
		`{"kind":"ssh","host":"vps.example","user":"u","key":"relatif","fingerprint":"` + fp + `"}`,
		`{"kind":"ssh","host":"vps.example","user":"u","key":"/k","fingerprint":"` + fp + `","ssh_port":70000}`,
		`{"kind":"custom","scheme":"ftp","host":"h.example","up_port":1}`,
		`{"kind":"custom","scheme":"http","host":"h.example","up_port":0}`,
		`{"kind":"custom","scheme":"http","host":"h.example","up_port":1,"user":"u","password":"has space"}`,
		`{"kind":"custom","scheme":"http","host":"h.example","up_port":1,"password":"tanpa-user"}`,
		`{"kind":"custom","scheme":"http","host":"h.example","up_port":1,"user":"u\nx","password":"p"}`,
		`{"kind":"tor","bogus":1}`, `nope`,
	}
	for _, b := range bad {
		if c, _ := o.Post("/api/egress/sources", b); c != 400 {
			t.Errorf("harus 400: %.90s -> %d", b, c)
		}
	}
	if strings.Contains(o.Calls(), "[add]") {
		t.Fatalf("masukan tak sah sampai ke lab: %s", o.Calls())
	}
}

func TestEgressAddPasswordGoesViaStdinOnlyAndIsRedacted(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	c, b := o.Post("/api/egress/sources", `{"kind":"custom","id":"kantor","scheme":"http","host":"up.example","up_port":3128,"user":"u1","password":"Sandi-Proxy-987"}`)
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	calls := o.Calls()
	if !strings.Contains(calls, "CALL:[egress][add][custom][--id][kantor][--scheme][http][--host][up.example][--up-port][3128][--user][u1]") {
		t.Fatalf("argumen salah: %s", calls)
	}
	if strings.Contains(strings.SplitN(calls, " STDIN=", 2)[0], "Sandi-Proxy-987") {
		t.Fatal("password proxy tidak boleh ada di argumen proses")
	}
	if strings.Contains(b, "Sandi-Proxy-987") || !strings.Contains(b, "[disembunyikan]") {
		t.Fatalf("password harus disamarkan dari jawaban: %s", b)
	}
	okSSH := `{"kind":"ssh","id":"vps1","host":"vps.example","user":"tunnel","key":"/opt/keys/.ssh/vps","fingerprint":"SHA256:` + strings.Repeat("B", 43) + `"}`
	if c, b := o.Post("/api/egress/sources", okSSH); c != 200 || !strings.Contains(o.Calls(), "[--ssh-port][22]") {
		t.Fatalf("ssh sah ditolak: %d %s %s", c, b, o.Calls())
	}
}

// Akun dan URL langganan adalah rahasia: hanya lewat stdin, tidak pernah di argumen, jawaban, job, atau audit.
func TestEgressAddAccountsGoViaStdinOnly(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	link := "trojan://Sandi-Rahasia-987@sg1.example:443#SG"
	body := `{"kind":"proxy","id":"akun","accounts":"` + link + `","tls":"verify","allow_http":true}`
	if c, _ := o.Post("/api/egress/sources", body); c != 403 || strings.Contains(o.Calls(), "[add]") {
		t.Fatalf("tanpa step-up harus ditolak: %d %s", c, o.Calls())
	}
	o.Stepup()
	c, b := o.Post("/api/egress/sources", body)
	if c != 200 || strings.Contains(b, "Sandi-Rahasia-987") || !strings.Contains(b, "[disembunyikan]") {
		t.Fatalf("%d %s", c, b)
	}
	calls := o.Calls()
	if !strings.Contains(calls, "CALL:[egress][add][proxy][--id][akun][--tls][verify][--allow-http] STDIN=["+link) {
		t.Fatalf("argumen atau stdin salah: %s", calls)
	}
	for _, p := range []string{"/api/jobs", "/api/audit"} {
		if c, b := o.GetJSON(p); c != 200 || strings.Contains(b, "Sandi-Rahasia-987") || strings.Contains(b, "sg1.example") {
			t.Fatalf("%s membocorkan akun: %d %s", p, c, b)
		}
	}
	big := strings.Repeat("a", 200<<10) // jauh di atas batas badan bawaan
	if c, _ := o.Post("/api/egress/sources", `{"kind":"proxy","accounts":"`+big+`"}`); c != 200 {
		t.Fatalf("tempelan 200 KB harus diterima: %d", c)
	}
	n := len(o.Calls())
	for _, bad := range []string{`{"kind":"proxy"}`, `{"kind":"proxy","accounts":"  "}`, `{"kind":"proxy","accounts":"x","tls":"off"}`, `{"kind":"proxy","id":"A b","accounts":"x"}`, `{"kind":"proxy","accounts":"` + strings.Repeat("a", 1<<20+1) + `"}`} {
		if c, _ := o.Post("/api/egress/sources", bad); c != 400 {
			t.Errorf("harus 400: %.60s -> %d", bad, c)
		}
	}
	if c, _ := o.Post("/api/egress/sources", `{"kind":"proxy","accounts":"`+strings.Repeat("a", 3<<20)+`"}`); c != 413 {
		t.Errorf("badan 3 MB harus 413, dapat %d", c)
	}
	if len(o.Calls()) != n {
		t.Fatal("masukan tak sah sampai ke lab")
	}
}

func TestEgressServersPickDelayRefresh(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	if c, b := o.GetJSON("/api/egress/akun/servers"); c != 200 || !strings.Contains(b, `"key":"0123456789ab"`) {
		t.Fatalf("%d %s", c, b)
	}
	if c, b := o.Post("/api/egress/akun/delay", `{}`); c != 200 || !strings.Contains(b, `"ms":42`) {
		t.Fatalf("%d %s", c, b)
	}
	for _, p := range [][2]string{{"/api/egress/akun/pick", `{"server":"auto"}`}, {"/api/egress/akun/refresh", `{}`}} {
		if c, _ := o.Post(p[0], p[1]); c != 403 {
			t.Errorf("%s tanpa step-up: %d", p[0], c)
		}
	}
	o.Stepup()
	for _, bad := range []string{`{}`, `{"server":""}`, `{"server":"--help"}`, `{"server":"0123456789AB"}`, `{"server":"auto;id"}`, `{"server":"auto","x":1}`} {
		if c, _ := o.Post("/api/egress/akun/pick", bad); c != 400 {
			t.Errorf("pick %s: %d", bad, c)
		}
	}
	if c, _ := o.Post("/api/egress/Bad/pick", `{"server":"auto"}`); c != 400 {
		t.Errorf("id buruk: %d", c)
	}
	if c, _ := o.GetJSON("/api/egress/Bad/servers"); c != 400 {
		t.Errorf("id buruk: %d", c)
	}
	for _, p := range [][2]string{{"/api/egress/akun/pick", `{"server":"0123456789ab"}`}, {"/api/egress/akun/refresh", `{}`}} {
		if c, b := o.Post(p[0], p[1]); c != 200 {
			t.Errorf("%s: %d %s", p[0], c, b)
		}
	}
	for _, want := range []string{"CALL:[egress][pick][akun][0123456789ab]", "CALL:[egress][refresh][akun]", "CALL:[egress][delay][akun]", "CALL:[egress][servers][akun]"} {
		if !strings.Contains(o.Calls(), want) {
			t.Errorf("tidak ada %s", want)
		}
	}
}

func TestEgressInstallToolOnlyTorAndCustom(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	for _, k := range []string{"", "ssh", "brew", "tor;id"} {
		if c, _ := o.Post("/api/egress/install-tool", `{"kind":"`+k+`"}`); c != 400 {
			t.Errorf("kind %q harus 400, dapat %d", k, c)
		}
	}
	if c, _ := o.Post("/api/egress/install-tool", `{"kind":"tor"}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[egress][install-tool][tor]") {
		t.Fatalf("tor: %s", o.Calls())
	}
}

// ---------------------------------------------------------------- DNS terenkripsi (lab doh)

func TestDohProvidersMatchLab(t *testing.T) {
	if !reflect.DeepEqual(warp.DohProviders, []string{"cloudflare", "quad9", "google"}) {
		t.Fatalf("DohProviders berubah tanpa disengaja: %v", warp.DohProviders)
	}
}

func TestDohStatusPassesThrough(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	c, b := o.GetJSON("/api/doh")
	if c != 200 || !strings.Contains(b, `"providers":["cloudflare","quad9","google"]`) || !strings.Contains(o.Calls(), "CALL:[doh][status]") {
		t.Fatalf("%d %s", c, b)
	}
}

func TestDohOnNeedsStepUpValidPasswordAndKnownProvider(t *testing.T) {
	resetSudoLimiter()
	o := testenv.NewWarpEnv(t)
	before := o.Calls()
	if c, _ := o.Post("/api/doh/on", `{"password":"Sandi-Rahasia-123","provider":"cloudflare"}`); c == 200 || o.Calls() != before {
		t.Fatalf("tanpa step-up harus ditolak: %d", c)
	}
	o.Stepup()
	for _, p := range []string{"", "Cloudflare", "evil.example", "cloudflare;id", "../x", "--password-stdin", " cloudflare", "1.1.1.1"} {
		body, _ := json.Marshal(map[string]string{"password": "Sandi-Rahasia-123", "provider": p})
		if c, _ := o.Post("/api/doh/on", string(body)); c != 400 {
			t.Errorf("penyedia %q harus 400, dapat %d", p, c)
		}
	}
	if c, _ := o.Post("/api/doh/on", `{"password":"","provider":"cloudflare"}`); c != 400 {
		t.Errorf("password kosong harus 400, dapat %d", c)
	}
	if o.Calls() != before {
		t.Fatalf("masukan tak sah tidak boleh sampai ke lab: %s", o.Calls())
	}
}

func TestDohOnSendsPasswordOnlyViaStdinAndMasksIt(t *testing.T) {
	resetSudoLimiter()
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	c, b := o.Post("/api/doh/on", `{"password":"Sandi-Rahasia-123","provider":"quad9"}`)
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[doh][on][--provider][quad9][--password-stdin]") {
		t.Fatalf("argumen salah: %s", o.Calls())
	}
	if strings.Contains(strings.SplitN(o.Calls(), " STDIN=", 2)[0], "Sandi-Rahasia-123") {
		t.Fatal("password tidak boleh ada di argumen proses")
	}
	if strings.Contains(b, "Sandi-Rahasia-123") || !strings.Contains(b, "[disembunyikan]") {
		t.Fatalf("password harus disamarkan dari jawaban: %s", b)
	}
}

func TestDohOnWrongPasswordIsRejectedAndSharesTheLockout(t *testing.T) {
	resetSudoLimiter()
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	for i := 0; i < 3; i++ {
		if c, _ := o.Post("/api/doh/on", `{"password":"salah","provider":"cloudflare"}`); c != 403 {
			t.Fatalf("percobaan %d: harus 403, dapat %d", i+1, c)
		}
	}
	for i := 0; i < 2; i++ {
		if c, _ := o.Post("/api/warp/install", `{"password":"salah"}`); c != 403 {
			t.Fatalf("warp percobaan %d: harus 403, dapat %d", i+1, c)
		}
	}
	n := strings.Count(o.Calls(), "--password-stdin")
	if c, _ := o.Post("/api/doh/on", `{"password":"Sandi-Benar","provider":"cloudflare"}`); c != 429 {
		t.Fatalf("setelah 5 salah gabungan harus 429, dapat %d", c)
	}
	if strings.Count(o.Calls(), "--password-stdin") != n {
		t.Fatal("saat dikunci, password tidak boleh diteruskan ke sudo")
	}
	resetSudoLimiter()
}

func TestDohOffNeedsStepUpButNoPassword(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	before := o.Calls()
	if c, _ := o.Post("/api/doh/off", `{}`); c == 200 || o.Calls() != before {
		t.Fatalf("tanpa step-up harus ditolak: %d", c)
	}
	o.Stepup()
	if c, b := o.Post("/api/doh/off", `{}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[doh][off]") || strings.Contains(o.Calls(), "--password-stdin") {
		t.Fatalf("mematikan tidak boleh meminta password: %s", o.Calls())
	}
}

func TestDohTestValidatesProviderAndPassesThrough(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	before := o.Calls()
	for _, p := range []string{"evil", "cloudflare;id", "--x", "CLOUDFLARE"} {
		body, _ := json.Marshal(map[string]string{"provider": p})
		if c, _ := o.Post("/api/doh/test", string(body)); c != 400 {
			t.Errorf("penyedia %q harus 400, dapat %d", p, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("penyedia tak sah tidak boleh sampai ke lab: %s", o.Calls())
	}
	c, b := o.Post("/api/doh/test", `{"provider":"google"}`)
	if c != 200 || !strings.Contains(b, `"intercepted":true`) || !strings.Contains(o.Calls(), "CALL:[doh][test][--provider][google]") {
		t.Fatalf("%d %s | %s", c, b, o.Calls())
	}
}

const vpsLine = "MACPANEL-PROXY v1 user=macpanel-proxy port=2222,22 hostkey=SHA256:"

func TestVpsWizardMapsToLab(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	fp := strings.Repeat("A", 43)
	finish, _ := json.Marshal(map[string]string{"result": "Selesai.\n  " + vpsLine[:40] + "\r\n" + vpsLine[40:] + fp + "\nroot@vps:~# "})
	posts := [][2]string{{"/api/egress-vps", `{"id":"vps-sg","host":"vps.example"}`}, {"/api/egress-vps/vps-sg/finish", string(finish)}, {"/api/egress-vps/vps-sg/cancel", `{}`}}
	before := o.Calls()
	for _, p := range posts {
		if c, _ := o.Post(p[0], p[1]); c != 403 {
			t.Errorf("%s tanpa step-up harus 403, dapat %d", p[0], c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil tanpa step-up: %s", o.Calls())
	}
	o.Stepup()
	for _, p := range posts {
		if c, b := o.Post(p[0], p[1]); c != 200 {
			t.Errorf("%s: %d %s", p[0], c, b)
		}
	}
	for _, want := range []string{
		"CALL:[egress][vps][prepare][vps-sg][--host][vps.example][--ssh-port][22]",
		"CALL:[egress][vps][finish][vps-sg][" + vpsLine + fp + "]",
		"CALL:[egress][vps][cancel][vps-sg]",
	} {
		if !strings.Contains(o.Calls(), want) {
			t.Errorf("tidak ada %s di:\n%s", want, o.Calls())
		}
	}
}

func TestVpsWizardRejectsBadInput(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	fp := strings.Repeat("A", 43)
	for _, tc := range [][2]string{
		{"/api/egress-vps", `{"id":"Bad","host":"vps.example"}`}, {"/api/egress-vps", `{"id":"","host":"vps.example"}`},
		{"/api/egress-vps", `{"id":"v1","host":"a;id"}`}, {"/api/egress-vps", `{"id":"v1","host":"-oProxyCommand=x"}`},
		{"/api/egress-vps", `{"id":"v1","host":"h.example","ssh_port":70000}`}, {"/api/egress-vps", `{"id":"v1","host":"h.example","user":"root"}`},
		{"/api/egress-vps/Bad/finish", `{"result":"` + vpsLine + fp + `"}`}, {"/api/egress-vps/v1/finish", `{"result":"x"}`},
		{"/api/egress-vps/v1/finish", `{"result":"MACPANEL-PROXY v1 user=root port=22 hostkey=SHA256:` + fp + `"}`},
		{"/api/egress-vps/v1/finish", `{"result":"` + vpsLine + `pendek"}`}, {"/api/egress-vps/Bad/cancel", `{}`},
	} {
		if c, b := o.Post(tc[0], tc[1]); c != 400 {
			t.Errorf("%s %s harus 400, dapat %d %s", tc[0], tc[1], c, b)
		}
	}
	if c, _ := o.GetJSON("/api/egress-vps/Bad"); c != 400 {
		t.Errorf("GET id buruk: %d", c)
	}
	if strings.Contains(o.Calls(), "[egress]") {
		t.Fatalf("masukan tak sah sampai ke lab: %s", o.Calls())
	}
}

// Penyaring rahasia (Scrub) mengganti deretan 40+ karakter; kunci publik di perintah VPS harus tetap utuh.
func TestVpsScriptIsNotScrubbedAndPassesLanguage(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	c, b := o.GetJSON("/api/egress-vps/vps-sg?lang=en")
	if c != 200 || !strings.Contains(b, "ssh-ed25519 "+strings.Repeat("A", 68)+" key=x en") || strings.Contains(b, "disamarkan") {
		t.Fatalf("%d %s", c, b)
	}
	if o.GetJSON("/api/egress-vps/vps-sg?lang=x;id"); !strings.Contains(o.Calls(), "[script][vps-sg][--json][--lang][id]") || strings.Contains(o.Calls(), "x;id") {
		t.Fatalf("bahasa tak dikenal harus jatuh ke id: %s", o.Calls())
	}
}

func TestVpsResultPatternMatchesCLI(t *testing.T) {
	py, err := os.ReadFile("../../cli/labcli/vpsscript.py")
	if err != nil {
		t.Fatal(err)
	}
	want := `RESULT_RE = re.compile(r"MACPANEL-PROXY v1 user=(macpanel-[a-z0-9]{1,20}) port=(-|[0-9]{1,5}(?:,[0-9]{1,5}){0,7}) hostkey=(SHA256:[A-Za-z0-9+/]{43})`
	if !strings.Contains(string(py), want) {
		t.Fatal("RESULT_RE di CLI berubah; samakan resultRE di internal/warp/vps.go")
	}
}
