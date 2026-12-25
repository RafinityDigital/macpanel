package server_test

import (
	"encoding/json"
	"fmt"
	"os"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// restarted: aplikasi panel baru di atas database, kunci, dan folder yang sama, seperti setelah panel dimulai ulang (deploy panel, reboot, crash).
func restarted(a *core.App) *core.App {
	b := server.NewApp(a.Store, a.Key, a.Cfg)
	b.Now, b.LabBin, b.Home, b.Root, b.Wwwroot, b.SitesDir, b.ApacheDir = a.Now, a.LabBin, a.Home, a.Root, a.Wwwroot, a.SitesDir, a.ApacheDir
	b.NginxDir, b.CertDir, b.LogDir, b.ErrLog = a.NginxDir, a.CertDir, a.LogDir, a.ErrLog
	b.Timeout, b.LongTimeout, b.ProbeAddr = a.Timeout, a.LongTimeout, ""
	a.Store.MarkStaleJobs(a.Now())
	return b
}

func pushBody(n int) string {
	return fmt.Sprintf(`{"ref":"refs/heads/main","after":"%07x"}`, n)
}

func instantHookWait(t *testing.T) *[]time.Duration {
	old := deploy.HookWait
	t.Cleanup(func() { deploy.HookWait = old })
	var waits []time.Duration
	deploy.HookWait = func(d time.Duration) { waits = append(waits, d) }
	return &waits
}

// Push yang sedang dikerjakan atau masih menunggu saat panel mati dulu hilang tanpa bekas: situs tertinggal di commit lama sampai ada push berikutnya.
func TestWebhookPushSurvivesPanelRestart(t *testing.T) {
	waits := instantHookWait(t)
	o := testenv.NewOpsEnv(t, "")
	o.App.LongTimeout = 20 * time.Second
	sec := testenv.SetupHook(t, o)
	runs := func() int { return strings.Count(o.Calls(), "CALL:[deploy][run][demo]") }

	o.App.Mu.Lock() // pekerjaan lain memegang giliran; panel mati sebelum deploy sempat berjalan (kunci ini tidak pernah dilepas)
	for n := 1; n <= 2; n++ {
		if w := o.Hook("demo", pushBody(n), testenv.Sign(sec, pushBody(n)), "push", fmt.Sprintf("r%d", n), "1.1.1.1"); w.Code != 202 {
			t.Fatalf("push %d: %d %s", n, w.Code, w.Body.String())
		}
	}
	if runs() != 0 {
		t.Fatal("deploy seharusnya belum berjalan")
	}

	b := restarted(o.App)
	deploy.HookHandler(b) // dipanggil sekali saat `panel serve` mulai
	b.BG.Wait()
	if runs() != 1 {
		t.Fatalf("push yang tertunda harus dijalankan tepat sekali setelah panel hidup lagi, dapat %d", runs())
	}
	if len(*waits) == 0 || (*waits)[0] != deploy.HookMinGap {
		t.Errorf("deploy susulan menunggu jeda dulu (proses lama bisa masih menutup diri): %v", *waits)
	}
	if j := o.Do("GET", "/api/jobs", "", o.Cookie, "", nil).Body.String(); !strings.Contains(j, "0000002") {
		t.Errorf("susulan membawa commit terbaru: %s", j)
	}

	// Yang sudah dikerjakan tidak diulang pada restart berikutnya.
	c := restarted(b)
	deploy.HookHandler(c)
	c.BG.Wait()
	if runs() != 1 {
		t.Fatalf("push yang sudah selesai dijalankan lagi: %d", runs())
	}
}

// Deploy yang justru membuat panel mati tidak boleh mengulang dirinya selamanya, dan push yang sudah basi atau webhook yang dimatikan tidak dijalankan.
func TestWebhookResumeIsBounded(t *testing.T) {
	instantHookWait(t)
	for name, tc := range map[string]struct {
		between func(o siteEnv, a *core.App)
		later   time.Duration
		want    int
	}{
		"webhook dimatikan": {func(o siteEnv, a *core.App) {
			h := a.Store.GetHook("demo")
			h.Enabled = false
			a.Store.PutHook(h)
		}, time.Minute, 0},
		"webhook dihapus": {func(o siteEnv, a *core.App) { a.Store.DeleteHook("demo") }, time.Minute, 0},
		"branch diganti": {func(o siteEnv, a *core.App) {
			h := a.Store.GetHook("demo")
			h.Branch = "rilis"
			a.Store.PutHook(h)
		}, time.Minute, 0},
		"mati lebih dari sehari": {nil, 25 * time.Hour, 0},
		"mati sebentar":          {nil, time.Hour, 1},
	} {
		t.Run(name, func(t *testing.T) {
			o := testenv.NewOpsEnv(t, "")
			sec := testenv.SetupHook(t, o)
			o.App.Mu.Lock()
			o.Hook("demo", pushBody(7), testenv.Sign(sec, pushBody(7)), "push", "b-"+name, "1.1.1.1")
			if tc.between != nil {
				tc.between(o, o.App)
			}
			b := restarted(o.App)
			now := o.Now().Add(tc.later)
			b.Now = func() time.Time { return now }
			deploy.HookHandler(b)
			b.BG.Wait()
			if n := strings.Count(o.Calls(), "CALL:[deploy][run][demo]"); n != tc.want {
				t.Errorf("deploy %d kali, seharusnya %d", n, tc.want)
			}
		})
	}
	// Panel mati berulang selagi deploy yang sama berjalan: dicoba lagi paling banyak dua kali.
	o := testenv.NewOpsEnv(t, "")
	sec := testenv.SetupHook(t, o)
	o.App.Mu.Lock()
	o.Hook("demo", pushBody(8), testenv.Sign(sec, pushBody(8)), "push", "loop", "1.1.1.1")
	a := o.App
	jobs := func() (n int) {
		o.App.Store.DB.QueryRow("SELECT count(*) FROM jobs WHERE action LIKE 'webhook_deploy %'").Scan(&n)
		return n
	}
	for i := 0; i < 5; i++ {
		a = restarted(a)
		a.Mu.Lock() // mati lagi sebelum selesai
		deploy.HookHandler(a)
		time.Sleep(50 * time.Millisecond)
	}
	if n := jobs(); n != 3 {
		t.Errorf("job %d kali (1 asli + 2 ulangan)", n)
	}
}

// Webhook milik situs yang sudah tidak dilayani: tanda tangannya masih sah, tetapi dulu setiap push membuat job gagal.
func TestPushToPausedSiteIsAcknowledgedWithoutAJob(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	sec := testenv.SetupHook(t, o)
	f := o.App.SiteFile("demo")
	os.Rename(f, f+".disabled")
	w := o.Hook("demo", pushBody(3), testenv.Sign(sec, pushBody(3)), "push", "p1", "1.1.1.1")
	o.App.BG.Wait()
	if w.Code != 202 || !strings.Contains(w.Body.String(), "ignored") || strings.Contains(o.Calls(), "[deploy]") {
		t.Fatalf("%d %s", w.Code, w.Body.String())
	}
	os.Rename(f+".disabled", f)
	if w := o.Hook("demo", pushBody(3), testenv.Sign(sec, pushBody(3)), "push", "p1", "1.1.1.1"); !strings.Contains(w.Body.String(), "job") {
		t.Errorf("pengiriman yang sama setelah situs aktif lagi harus dijalankan: %s", w.Body.String())
	}
	o.App.BG.Wait()
}

// Langkah yang ditawarkan `lab deploy info` harus diterima panel. Dulu go_build, pip_install, dan app_restart ditolak "langkah tidak dikenal": deploy
// proyek Go, Python, dan Next.js dari panel (manual maupun webhook) tidak pernah bisa menerapkan kode baru.
func TestEveryStepTheCLIOffersIsAccepted(t *testing.T) {
	src, err := os.ReadFile("../../cli/labcli/deploy.py")
	if err != nil {
		t.Fatal(err)
	}
	_, body, _ := strings.Cut(string(src), "def available(")
	body, _, _ = strings.Cut(body, "\n\n\n")
	ids := map[string]bool{}
	for _, m := range regexp.MustCompile(`\("([a-z_]+)", f?"`).FindAllStringSubmatch(body, -1) {
		ids[m[1]] = true
	}
	if len(ids) < 13 || !ids["go_build"] || !ids["git_pull"] {
		t.Fatalf("daftar langkah CLI tidak terbaca: %v", ids)
	}
	o := testenv.NewOpsEnv(t, "")
	o.App.LongTimeout = 20 * time.Second
	o.Stepup()
	for id := range ids {
		if c, b := o.Post("/api/sites/demo/deploy", `{"steps":["`+id+`"]}`); c != 202 {
			t.Errorf("deploy %s: %d %s", id, c, b)
		}
		if c, b := o.Post("/api/sites/demo/hook", `{"enabled":true,"branch":"main","steps":["`+id+`"]}`); c != 200 {
			t.Errorf("webhook %s: %d %s", id, c, b)
		}
	}
	o.App.BG.Wait()
}

// Hapus situs = tidak ada sisa di panel. Dulu webhook-nya tetap hidup: situs baru bernama sama mewarisi secret dan langkah lama.
func TestRemovingASiteForgetsItsWebhook(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	testenv.SetupHook(t, o)
	enc := o.App.Store.GetHook("demo").SecretEnc
	auth := func(name string) error {
		_, err := os.Stat(sites.AuthFile(o.App, name))
		return err
	}
	o.Post("/api/sites/demo/auth/users", `{"user":"tim","password":"kata-sandi-1"}`)
	o.Post("/api/sites", `{"name":"demo","target":"3000"}`) // ditolak lab: nama masih dipakai
	if o.App.Store.GetHook("demo") == nil || auth("demo") != nil {
		t.Fatal("situs yang masih ada tidak boleh kehilangan webhook atau penggunanya")
	}
	conf := o.App.SiteFile("demo")
	b, _ := os.ReadFile(conf)
	os.Remove(conf) // yang dikerjakan `lab site remove`
	if c, b := o.Post("/api/sites/demo/remove", `{"confirm":"demo"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if o.App.Store.GetHook("demo") != nil || auth("demo") == nil {
		t.Error("webhook atau pengguna kata sandi dasar tertinggal setelah situs dihapus")
	}
	os.WriteFile(conf, b, 0o644)
	// Dihapus lewat terminal (panel tidak tahu), lalu dibuat lagi lewat panel dengan nama yang sama.
	for path, body := range map[string]string{
		"/api/sites":            `{"name":"toko","target":"3000"}`,
		"/api/installer":        `{"kind":"laravel","name":"toko"}`,
		"/api/sites/demo/clone": `{"dst":"toko"}`,
	} {
		o.App.Store.PutHook(&store.Hook{Site: "toko", SecretEnc: enc, Branch: "main", Steps: []string{"git_pull"}, Enabled: true})
		os.WriteFile(sites.AuthFile(o.App, "toko"), []byte("tim:x\n"), 0o600)
		if c, b := o.Post(path, body); c != 200 && c != 202 {
			t.Fatalf("%s: %d %s", path, c, b)
		}
		if o.App.Store.GetHook("toko") != nil || auth("toko") == nil {
			t.Errorf("%s: situs baru mewarisi webhook atau pengguna situs lama", path)
		}
	}
	o.App.BG.Wait()
}

// Nama yang dilindungi panel (mis. hello) dulu diterima pemasang dan kloning: situsnya jadi, tetapi panel menolak mengelola atau menghapusnya.
func TestInstallerAndCloneRefuseNamesThePanelCannotManage(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.App.LongTimeout = 20 * time.Second
	o.Stepup()
	for name := range core.ProtectedSites {
		for path, body := range map[string]string{
			"/api/installer":        `{"kind":"laravel","name":"` + name + `"}`,
			"/api/sites/demo/clone": `{"dst":"` + name + `"}`,
			"/api/sites":            `{"name":"` + name + `","target":"3000"}`,
		} {
			if c, b := o.Post(path, body); c != 400 {
				t.Errorf("%s %s: %d %s", path, name, c, b)
			}
		}
	}
	if strings.Contains(o.Calls(), "[appinstall]") || strings.Contains(o.Calls(), "[siteclone]") {
		t.Error("lab tidak boleh dipanggil untuk nama yang ditolak")
	}
}

// Akses publik situs yang dijeda atau sudah hilang harus tetap bisa ditutup dari panel.
func TestPublicAccessOfAPausedSiteCanBeClosed(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	f := o.App.SiteFile("demo")
	os.Rename(f, f+".disabled")
	if c, b := o.Post("/api/sites/demo/public/off", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[public][off][demo]") {
		t.Fatalf("%d %s", c, b)
	}
	if c, _ := o.Post("/api/sites/..%2Fx/public/off", `{}`); c != 400 && c != 404 {
		t.Errorf("nama buruk: %d", c)
	}
}

// Pesan commit seperti "ganti password: x" kena penyamar rahasia panel. Dulu tanda kutip penutup JSON ikut tertelan, sehingga tab Deploy gagal dibuka.
// CLI kini menulisnya sebagai \u003a (public.py dump; diuji di cli/tests/test_installer_matrix.py); ini memastikan panel membacanya utuh.
func TestDeployInfoSurvivesSecretLookingCommitMessages(t *testing.T) {
	line := `{"site": "demo", "dir": "/x", "php": "8.4", "steps": [], "git": {"branch": "main", "commit": "abc1234 perbaiki reset password\u003a x", "dirty": false, "remote": true}}`
	o := testenv.NewOpsEnv(t, "printf '%s\\n' '"+strings.ReplaceAll(line, `\`, `\`)+"'")
	c, b := o.GetJSON("/api/sites/demo/deploy")
	var d struct{ Git struct{ Commit string } }
	json.Unmarshal([]byte(b), &d)
	if c != 200 || d.Git.Commit != "abc1234 perbaiki reset password: x" {
		t.Fatalf("%d %s", c, b)
	}
}

// Menyimpan bisa menunggu giliran di belakang aksi panjang (ganti akhiran domain, kloning). Yang terjadi selama menunggu tidak boleh ditimpa: dulu situs yang
// baru dijeda aktif lagi (dan punya dua config), dan akhiran domain yang baru diganti kembali ke yang lama.
func TestSavingWhileWaitingDoesNotUndoWhatHappenedMeanwhile(t *testing.T) {
	for _, act := range []string{"dijeda", "diubah", "dihapus"} {
		for _, via := range []string{"editor", "formulir", "versi"} {
			t.Run(act+"/"+via, func(t *testing.T) {
				o := testenv.NewSiteEnv(t)
				o.Stepup()
				putSite(t, o, o.Home, "statis")
				a := testenv.AppOf(o)
				f := a.SiteFile("toko")
				old := o.SiteConf("toko")
				a.Store.AddVersion("toko", "admin", old, "awal", a.Now())
				id := a.Store.Versions("toko")[0].ID
				save := map[string]func() (int, string){
					"editor":   func() (int, string) { return o.RawEdit("toko", old+"# baru\n") },
					"formulir": func() (int, string) { return saveModel(o, "toko", siteSettings(t, o, "toko").Model, false) },
					"versi":    func() (int, string) { return o.Post("/api/sites/toko/restore", fmt.Sprintf(`{"id":%d}`, id)) },
				}[via]
				a.Mu.Lock() // aksi panjang sedang berjalan
				type reply struct {
					code int
					body string
				}
				got := make(chan reply, 1)
				go func() { c, b := save(); got <- reply{c, b} }()
				time.Sleep(400 * time.Millisecond)
				want := ""
				switch act {
				case "dijeda":
					os.Rename(f, f+".disabled")
				case "dihapus":
					os.Remove(f)
				case "diubah":
					want = strings.ReplaceAll(old, "toko.lab", "toko.test")
					os.WriteFile(f, []byte(want), 0o644)
				}
				a.Mu.Unlock()
				r := <-got
				if now := o.SiteConf("toko"); now != want {
					t.Errorf("config ditimpa (%d %s):\n%s", r.code, r.body, now)
				}
				if r.code == 200 || !strings.Contains(r.body, "muat ulang") {
					t.Errorf("jawaban: %d %s", r.code, r.body)
				}
			})
		}
	}
}
