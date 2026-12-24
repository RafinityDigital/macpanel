package server_test

import (
	"encoding/json"
	"reflect"
	"sort"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/firewall"
	"github.com/RafinityDigital/macpanel/internal/fwhelper"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func keys(m map[int]string) []int {
	out := []int{}
	for p := range m {
		out = append(out, p)
	}
	sort.Ints(out)
	return out
}

// Kontrak: daftar port terlindungi yang ditampilkan panel harus sama dengan yang ditegakkan helper.
func TestProtectedPortListsMatchHelper(t *testing.T) {
	if !reflect.DeepEqual(firewall.ProtectedAny, keys(fwhelper.ProtectedAny)) || !reflect.DeepEqual(firewall.ProtectedNone, keys(fwhelper.ProtectedNone)) {
		t.Fatalf("panel %v/%v berbeda dari helper %v/%v", firewall.ProtectedAny, firewall.ProtectedNone, keys(fwhelper.ProtectedAny), keys(fwhelper.ProtectedNone))
	}
	if firewall.MaxRevert != fwhelper.MaxRevert {
		t.Fatal("batas pengembalian panel berbeda dari helper")
	}
}

func TestFirewallStatusPassesHelperProofAndProtectedLists(t *testing.T) {
	o := testenv.NewFirewallEnv(t)
	c, b := o.GetJSON("/api/firewall")
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	var r struct {
		Helper struct {
			Reachable bool  `json:"reachable"`
			Active    []int `json:"active"`
		} `json:"helper"`
		Ports         []struct{ Port int } `json:"ports"`
		InstallCmd    string               `json:"install_cmd"`
		ProtectedNone []int                `json:"protected_none"`
	}
	if err := json.Unmarshal([]byte(b), &r); err != nil || !r.Helper.Reachable || len(r.Helper.Active) != 1 || len(r.Ports) != 1 || r.InstallCmd != "lab firewall install" || len(r.ProtectedNone) == 0 {
		t.Fatalf("status tidak lengkap: %s (%v)", b, err)
	}
}

func TestFirewallRuleNeedsStepUpAndValidInput(t *testing.T) {
	o := testenv.NewFirewallEnv(t)
	before := o.Calls()
	if c, _ := o.Post("/api/firewall/rules", `{"port":8080,"mode":"tailnet"}`); c == 200 || o.Calls() != before {
		t.Fatalf("tanpa step-up harus ditolak dan lab tidak boleh terpanggil: %d", c)
	}
	o.Stepup()
	bad := []string{`{}`, `{"port":0,"mode":"none"}`, `{"port":70000,"mode":"none"}`, `{"port":-1,"mode":"none"}`, `{"port":80,"mode":"allow"}`, `{"port":80}`, `{"port":"80","mode":"none"}`, `{"port":80,"mode":"none","revert_after":601}`, `{"port":80,"mode":"none","revert_after":-1}`, `{"port":80,"mode":"none","x":1}`, `nope`, `{"port":80,"mode":"none;id"}`}
	for _, body := range bad {
		if c, _ := o.Post("/api/firewall/rules", body); c != 400 {
			t.Errorf("harus ditolak (400): %s -> %d", body, c)
		}
	}
	if strings.Contains(o.Calls(), "[firewall]") {
		t.Fatalf("lab terpanggil oleh permintaan tak sah: %s", o.Calls())
	}
}

func TestFirewallRuleMapsToLabCommands(t *testing.T) {
	o := testenv.NewFirewallEnv(t)
	o.Stepup()
	for _, tc := range []struct{ body, want string }{
		{`{"port":8080,"mode":"tailnet"}`, "CALL:[firewall][block][8080][--allow][tailnet][--revert-after][0]"},
		{`{"port":3000,"mode":"none","revert_after":60}`, "CALL:[firewall][block][3000][--allow][none][--revert-after][60]"},
		{`{"port":8080,"mode":"remove"}`, "CALL:[firewall][unblock][8080][--revert-after][0]"},
	} {
		if c, b := o.Post("/api/firewall/rules", tc.body); c != 200 || !strings.Contains(o.Calls(), tc.want) {
			t.Fatalf("%s: %d %s\n%s", tc.body, c, b, o.Calls())
		}
	}
}

func TestFirewallConfirm(t *testing.T) {
	o := testenv.NewFirewallEnv(t)
	if c, b := o.Post("/api/firewall/confirm", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[firewall][confirm]") {
		t.Fatalf("confirm: %d %s %s", c, b, o.Calls())
	}
	if c, _ := o.Post("/api/firewall/confirm", `{"x":1}`); c != 400 {
		t.Fatal("body asing harus ditolak")
	}
}

func TestFirewallInstallNeedsStepUpAndSaneInput(t *testing.T) {
	firewall.ResetLimiter()
	o := testenv.NewFirewallEnv(t)
	before := o.Calls()
	if c, _ := o.Post("/api/firewall/install", `{"password":"rahasia"}`); c == 200 || o.Calls() != before {
		t.Fatalf("tanpa step-up harus ditolak dan lab tidak terpanggil: %d", c)
	}
	o.Stepup()
	for _, body := range []string{`{}`, `{"password":""}`, `{"password":"a\nb"}`, `{"password":"` + strings.Repeat("x", 257) + `"}`, `{"password":"x","extra":1}`, `nope`} {
		if c, _ := o.Post("/api/firewall/install", body); c != 400 {
			t.Errorf("harus 400: %.40s -> %d", body, c)
		}
	}
	if strings.Contains(o.Calls(), "[install]") {
		t.Fatalf("lab terpanggil oleh masukan tak sah: %s", o.Calls())
	}
}

func TestFirewallInstallPasswordGoesViaStdinNeverArgvAndNeverEchoedBack(t *testing.T) {
	firewall.ResetLimiter()
	o := testenv.NewFirewallEnv(t)
	o.Stepup()
	c, b := o.Post("/api/firewall/install", `{"password":"Sandi-Rahasia-123"}`)
	if c != 200 {
		t.Fatalf("install: %d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[firewall][install][--password-stdin]") {
		t.Fatalf("argumen salah: %s", o.Calls())
	}
	argv := strings.SplitN(o.Calls(), " STDIN=", 2)[0]
	if strings.Contains(argv, "Sandi-Rahasia-123") {
		t.Fatal("password tidak boleh ada di argumen proses")
	}
	if strings.Contains(b, "Sandi-Rahasia-123") {
		t.Fatalf("password tidak boleh kembali di jawaban/job: %s", b)
	}
	if !strings.Contains(b, "[disembunyikan]") {
		t.Fatalf("password yang kebetulan tercetak harus disamarkan: %s", b)
	}
}

func TestFirewallInstallWrongPasswordIs403AndLockoutAfterFive(t *testing.T) {
	firewall.ResetLimiter()
	o := testenv.NewFirewallEnv(t)
	o.Stepup()
	for i := 0; i < 5; i++ {
		if c, _ := o.Post("/api/firewall/install", `{"password":"salah"}`); c != 403 {
			t.Fatalf("percobaan %d: harus 403, dapat %d", i+1, c)
		}
	}
	n := strings.Count(o.Calls(), "[install]")
	if c, _ := o.Post("/api/firewall/install", `{"password":"Sandi-Benar"}`); c != 429 {
		t.Fatalf("setelah 5 salah harus 429, dapat %d", c)
	}
	if strings.Count(o.Calls(), "[install]") != n {
		t.Fatal("saat dikunci, password tidak boleh diteruskan ke sudo sama sekali")
	}
	firewall.ResetLimiter()
	if c, _ := o.Post("/api/firewall/install", `{"password":"Sandi-Benar"}`); c != 200 {
		t.Fatalf("setelah jendela berlalu harus bisa lagi: %d", c)
	}
}

func TestFirewallInstallSuccessResetsFailureCount(t *testing.T) {
	firewall.ResetLimiter()
	o := testenv.NewFirewallEnv(t)
	o.Stepup()
	for i := 0; i < 4; i++ {
		o.Post("/api/firewall/install", `{"password":"salah"}`)
	}
	if c, _ := o.Post("/api/firewall/install", `{"password":"Benar"}`); c != 200 {
		t.Fatalf("sukses: %d", c)
	}
	for i := 0; i < 4; i++ {
		if c, _ := o.Post("/api/firewall/install", `{"password":"salah"}`); c != 403 {
			t.Fatalf("hitungan harus kembali nol setelah sukses; percobaan %d -> %d", i+1, c)
		}
	}
}

func TestFirewallUninstallNeedsStepUpAndMapsToLab(t *testing.T) {
	o := testenv.NewFirewallEnv(t)
	before := o.Calls()
	if c, _ := o.Post("/api/firewall/uninstall", `{}`); c == 200 || o.Calls() != before {
		t.Fatalf("tanpa step-up harus ditolak: %d", c)
	}
	o.Stepup()
	if c, b := o.Post("/api/firewall/uninstall", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[firewall][uninstall]") {
		t.Fatalf("uninstall: %d %s %s", c, b, o.Calls())
	}
	if c, _ := o.Post("/api/firewall/uninstall", `{"x":1}`); c != 400 {
		t.Fatal("body asing harus ditolak")
	}
}

func TestFuzzHelperArgvOnlyStripsStdinPart(t *testing.T) {
	in := "CALL:[firewall][install][--password-stdin] STDIN=[zzflag-rahasia]\nCALL:[x][zzflag-di-argv] STDIN=[a]\n"
	got := argvOnly(in)
	if strings.Contains(got, "rahasia") || !strings.Contains(got, "zzflag-di-argv") {
		t.Fatalf("hanya bagian stdin yang boleh dibuang, argv harus tetap terlihat: %q", got)
	}
}

// Ringkasan dan Pantau membaca /api/system: daftar disk harus sama dengan sumbernya (`lab sys volumes`), termasuk disk eksternal.
func TestSystemInfoCarriesAllMountedVolumes(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.FakeSys)
	c, b := o.GetJSON("/api/system")
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	var r struct {
		Volumes []struct {
			Name string `json:"name"`
			Kind string `json:"kind"`
		} `json:"volumes"`
	}
	if err := json.Unmarshal([]byte(b), &r); err != nil || len(r.Volumes) != 2 || r.Volumes[1].Name != "HDD - RA" || r.Volumes[1].Kind != "external" {
		t.Fatalf("disk eksternal harus ikut di /api/system: %s (%v)", b, err)
	}
}
