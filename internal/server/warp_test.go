package server_test

import (
	"encoding/json"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/warp"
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
	bad := []string{
		`{"kind":"wireguard"}`, `{"kind":"ssh","host":"vps.example"}`, `{"kind":"tor","name":"a\nb"}`, `{"kind":"tor","name":"` + strings.Repeat("x", 41) + `"}`, `{"kind":"tor","id":"Bad Id"}`, `{"kind":"tor","id":"x"}`,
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
	if !strings.Contains(calls, "CALL:[egress][add][proxy][--id][akun][--name=][--tls][verify][--allow-http] STDIN=["+link) {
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

// Mengubah koneksi: rahasia baru hanya lewat stdin, tidak ada yang bocor ke jawaban, job, atau audit, dan semuanya butuh step-up.
func TestEgressEditMapsToLabAndHidesSecrets(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	link := "trojan://Sandi-Rahasia-987@sg1.example:443#SG"
	cases := [][3]string{
		{"/api/egress/akun/edit", `{"name":"-Akun rumah"}`, "CALL:[egress][edit][akun][--name=-Akun rumah]"},
		{"/api/egress/akun/edit", `{"accounts":"` + link + `","tls":"verify","allow_http":true}`, "CALL:[egress][edit][akun][--config-stdin][--tls][verify][--allow-http] STDIN=[" + link},
		{"/api/egress/kantor/edit", `{"name":"","scheme":"http","host":"up.example","up_port":3128,"user":"u1","password":"Sandi-Rahasia-987"}`, "CALL:[egress][edit][kantor][--name=][--scheme][http][--host][up.example][--up-port][3128][--user=u1] STDIN=[Sandi-Rahasia-987"},
		{"/api/egress/kantor/edit", `{"scheme":"http","host":"up.example","up_port":3128,"no_login":true}`, "[--up-port][3128][--no-login]"},
		{"/api/egress/akun/servers", `{"op":"add","accounts":"` + link + `"}`, "CALL:[egress][server][add][akun] STDIN=[" + link},
		{"/api/egress/akun/servers", `{"op":"rename","server":"0123456789ab","name":"-Satu"}`, "CALL:[egress][server][rename][akun][--][0123456789ab][-Satu]"},
		{"/api/egress/akun/servers", `{"op":"remove","server":"0123456789ab"}`, "CALL:[egress][server][remove][akun][0123456789ab]"},
	}
	before := o.Calls()
	for _, c := range cases {
		if code, _ := o.Post(c[0], c[1]); code != 403 {
			t.Errorf("tanpa step-up harus 403: %s %d", c[1], code)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil tanpa step-up: %s", o.Calls())
	}
	o.Stepup()
	for _, c := range cases {
		code, b := o.Post(c[0], c[1])
		if code != 200 || strings.Contains(b, "Sandi-Rahasia-987") {
			t.Errorf("%s: %d %s", c[1], code, b)
		}
		if !strings.Contains(o.Calls(), c[2]) {
			t.Errorf("tidak ada %s di:\n%s", c[2], o.Calls())
		}
	}
	for _, p := range []string{"/api/jobs", "/api/audit"} {
		if _, b := o.GetJSON(p); strings.Contains(b, "Sandi-Rahasia-987") || strings.Contains(b, "sg1.example") {
			t.Errorf("%s membocorkan rahasia: %s", p, b)
		}
	}
}

func TestEgressEditRejectsBadInput(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	for _, c := range [][2]string{
		{"/api/egress/Bad/edit", `{"name":"x"}`}, {"/api/egress/akun/edit", `{}`}, {"/api/egress/akun/edit", `{"name":"a\nb"}`},
		{"/api/egress/akun/edit", `{"accounts":"  "}`}, {"/api/egress/akun/edit", `{"accounts":"x","tls":"off"}`}, {"/api/egress/akun/edit", `{"accounts":"x","host":"h.example"}`},
		{"/api/egress/k1/edit", `{"host":"h.example"}`}, {"/api/egress/k1/edit", `{"scheme":"http","host":"-x","up_port":1}`}, {"/api/egress/k1/edit", `{"password":"p"}`},
		{"/api/egress/k1/edit", `{"scheme":"http","host":"h.example","up_port":1,"user":"u"}`}, {"/api/egress/k1/edit", `{"scheme":"http","host":"h.example","up_port":1,"user":"u","password":"p","no_login":true}`},
		{"/api/egress/akun/servers", `{"op":"hapus","server":"0123456789ab"}`}, {"/api/egress/akun/servers", `{"op":"remove","server":"auto"}`}, {"/api/egress/akun/servers", `{"op":"remove","server":"--x"}`},
		{"/api/egress/akun/servers", `{"op":"add","accounts":""}`}, {"/api/egress/akun/servers", `{"op":"rename","server":"0123456789ab","name":"` + strings.Repeat("x", 41) + `"}`},
	} {
		if code, b := o.Post(c[0], c[1]); code != 400 {
			t.Errorf("%s %s harus 400, dapat %d %s", c[0], c[1], code, b)
		}
	}
	if strings.Contains(o.Calls(), "[egress]") {
		t.Fatalf("masukan tak sah sampai ke lab: %s", o.Calls())
	}
}

func TestStrictAndWebrtcMapToLab(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	for _, p := range []string{"/api/warp/strict", "/api/webrtc/firefox"} {
		if c, _ := o.Post(p, `{"enabled":true}`); c != 403 {
			t.Errorf("%s tanpa step-up: %d", p, c)
		}
	}
	if c, b := o.GetJSON("/api/webrtc"); c != 200 || !strings.Contains(b, `"id":"chrome"`) {
		t.Errorf("status: %d %s", c, b)
	}
	o.Stepup()
	for _, c := range [][3]string{
		{"/api/warp/strict", "true", "CALL:[warp][strict][on]"}, {"/api/warp/strict", "false", "CALL:[warp][strict][off]"},
		{"/api/webrtc/firefox", "true", "CALL:[webrtc][on][firefox]"}, {"/api/webrtc/firefox", "false", "CALL:[webrtc][off][firefox]"},
	} {
		if code, b := o.Post(c[0], `{"enabled":`+c[1]+`}`); code != 200 || !strings.Contains(o.Calls(), c[2]) {
			t.Errorf("%v: %d %s", c, code, b)
		}
	}
	if c, _ := o.Post("/api/egress-vps", `{}`); c != 404 && c != 405 {
		t.Errorf("rute VPS lama harus hilang, dapat %d", c)
	}
}

// Cakupan Semua aplikasi: menyalakan dan mempertahankan butuh step-up; mematikan selalu bisa. Aksi lain tidak pernah sampai ke lab.
func TestTunActionsMapToLab(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	if c, b := o.GetJSON("/api/tun"); c != 200 || !strings.Contains(b, `"state":"off"`) {
		t.Errorf("status: %d %s", c, b)
	}
	for _, act := range []string{"trial", "keep"} {
		if c, _ := o.Post("/api/tun/"+act, `{}`); c != 403 {
			t.Errorf("%s tanpa step-up: %d", act, c)
		}
	}
	if c, b := o.Post("/api/tun/off", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[tun][off]") {
		t.Errorf("off tanpa step-up: %d %s", c, b)
	}
	o.Stepup()
	for _, act := range []string{"trial", "keep"} {
		if c, b := o.Post("/api/tun/"+act, `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[tun]["+act+"]") {
			t.Errorf("%s: %d %s", act, c, b)
		}
	}
	for _, act := range []string{"script", "status", "on"} {
		if c, _ := o.Post("/api/tun/"+act, `{}`); c != 400 {
			t.Errorf("%s harus 400: %d", act, c)
		}
	}
	if strings.Contains(o.Calls(), "[script]") {
		t.Error("aksi tak dikenal sampai ke lab")
	}
}

func TestTunSetupAndRemoveSendThePasswordOnlyViaStdin(t *testing.T) {
	for _, act := range []string{"setup", "remove"} {
		resetSudoLimiter()
		o := testenv.NewWarpEnv(t)
		if c, _ := o.Post("/api/tun/"+act, `{"password":"Sandi-Rahasia-123"}`); c == 200 || strings.Contains(o.Calls(), "[tun]["+act+"]") {
			t.Fatalf("%s tanpa step-up harus ditolak: %d", act, c)
		}
		o.Stepup()
		c, b := o.Post("/api/tun/"+act, `{"password":"Sandi-Rahasia-123"}`)
		if c != 200 || !strings.Contains(o.Calls(), "CALL:[tun]["+act+"][--password-stdin] STDIN=[Sandi-Rahasia-123]") {
			t.Fatalf("%s: %d %s %s", act, c, b, o.Calls())
		}
		if strings.Contains(b, "Sandi-Rahasia-123") {
			t.Fatalf("password bocor di jawaban: %s", b)
		}
		if c, _ := o.Post("/api/tun/"+act, `{"password":"salah"}`); c != 403 {
			t.Fatalf("%s password salah: %d", act, c)
		}
	}
	resetSudoLimiter()
}

// Mengembalikan jaringan tidak boleh antre di belakang pekerjaan panjang (pemulihan bisa berjam-jam) yang memegang kunci mutasi.
func TestTunOffDoesNotWaitForLongJobs(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	o.App.Mu.Lock()
	done := make(chan int, 1)
	go func() {
		c, _ := o.Post("/api/tun/off", `{}`)
		done <- c
	}()
	select {
	case c := <-done:
		o.App.Mu.Unlock()
		if c != 200 {
			t.Fatalf("off: %d", c)
		}
	case <-time.After(5 * time.Second):
		o.App.Mu.Unlock()
		<-done
		t.Fatal("off menunggu pekerjaan lain selesai")
	}
}
