package server_test

import (
	"net/http/httptest"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const wrongLogin = `{"name":"admin","password":"salah-salah-salah"}`

// burst mengirim n permintaan yang sama secara serentak dan menghitung jawaban per kode status.
func burst(n int, do func() *httptest.ResponseRecorder) map[int]int {
	var wg sync.WaitGroup
	var mu sync.Mutex
	codes := map[int]int{}
	start := make(chan struct{})
	for i := 0; i < n; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			<-start
			w := do()
			mu.Lock()
			codes[w.Code]++
			mu.Unlock()
		}()
	}
	close(start)
	wg.Wait()
	return codes
}

// doFrom mengirim permintaan dari satu alamat tailnet; trust = cookie perangkat tepercaya ("" = tidak ada).
func doFrom(a *core.App, ip, path, body, trust string) *httptest.ResponseRecorder {
	r := httptest.NewRequest("POST", path, strings.NewReader(body))
	r.RemoteAddr = ip + ":5555"
	r.Header.Set("Origin", "https://panel.lab")
	if trust != "" {
		r.Header.Set("Cookie", store.TrustCookie+"="+trust)
	}
	w := httptest.NewRecorder()
	server.Handler(a).ServeHTTP(w, r)
	return w
}

func countAudit(a *core.App, action string) (n int) {
	for _, r := range a.Store.RecentAudit(500) {
		if r.Action == action {
			n++
		}
	}
	return n
}

// Penguncian (5 percobaan per akun) harus tetap berlaku ketika percobaan datang serentak: pemeriksaan kunci dan pencatatan
// kegagalan adalah satu langkah. Tanpa itu, semua permintaan dalam satu ledakan lolos pemeriksaan sebelum kegagalan pertama tercatat,
// dan kode TOTP 6 digit bisa ditebak ratusan kali per jendela.
func TestLockoutHoldsUnderParallelTOTPGuesses(t *testing.T) {
	e := testenv.NewEnv(t)
	w1 := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil)
	c, cs := testenv.CookieOf(w1), testenv.CsrfOf(w1)
	if c == "" {
		t.Fatalf("login tahap kata sandi gagal: %d", w1.Code)
	}
	codes := burst(120, func() *httptest.ResponseRecorder {
		return e.Do("POST", "/api/auth/totp", `{"code":"000000"}`, c, cs, nil)
	})
	if codes[401] > core.MaxPerUser {
		t.Fatalf("%d tebakan TOTP dievaluasi dalam satu ledakan (batas %d per jendela): %v", codes[401], core.MaxPerUser, codes)
	}
	if codes[401]+codes[429] != 120 {
		t.Fatalf("jawaban tak terduga: %v", codes)
	}
}

func TestLockoutHoldsUnderParallelStepUpGuesses(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	codes := burst(8, func() *httptest.ResponseRecorder {
		return o.Do("POST", "/api/auth/stepup", `{"password":"salah-salah-salah"}`, o.Cookie, o.Csrf, nil)
	})
	if codes[400] > core.MaxPerUser {
		t.Fatalf("%d tebakan kata sandi step-up dievaluasi dalam satu ledakan (batas %d): %v", codes[400], core.MaxPerUser, codes)
	}
}

func TestLockoutHoldsUnderParallelLoginGuesses(t *testing.T) {
	e := testenv.NewEnv(t)
	codes := burst(8, func() *httptest.ResponseRecorder {
		return e.Do("POST", "/api/auth/login", wrongLogin, "", "", nil)
	})
	if codes[401] > core.MaxPerUser {
		t.Fatalf("%d tebakan kata sandi dievaluasi dalam satu ledakan (batas %d): %v", codes[401], core.MaxPerUser, codes)
	}
}

// Password sudo = password login Mac, jadi menebaknya lewat panel berarti menebak jalan ke root.
func TestLockoutHoldsUnderParallelSudoGuesses(t *testing.T) {
	resetSudoLimiter()
	defer resetSudoLimiter()
	o := testenv.NewOpsEnv(t, "sleep 0.3; exit 3") // sudo menahan jawaban beberapa detik setelah password salah
	o.Stepup()
	codes := burst(20, func() *httptest.ResponseRecorder {
		return o.Do("POST", "/api/warp/uninstall", `{"password":"salah"}`, o.Cookie, o.Csrf, nil)
	})
	if n := strings.Count(o.Calls(), "[warp][uninstall]"); n > core.SudoPass.Max || codes[403] > core.SudoPass.Max {
		t.Fatalf("%d tebakan password sudo diteruskan dalam satu ledakan (batas %d): %v", n, core.SudoPass.Max, codes)
	}
}

// Pemasangan pengelola firewall memakai pembatas yang sama, jadi harus lewat jalur yang sama (a.RunSudo), bukan salinannya sendiri.
func TestFirewallInstallSharesTheParallelSudoLimit(t *testing.T) {
	resetSudoLimiter()
	defer resetSudoLimiter()
	o := testenv.NewOpsEnv(t, "sleep 0.3; exit 3")
	o.Stepup()
	codes := burst(20, func() *httptest.ResponseRecorder {
		return o.Do("POST", "/api/firewall/install", `{"password":"salah"}`, o.Cookie, o.Csrf, nil)
	})
	if n := strings.Count(o.Calls(), "[firewall][install]"); n > core.SudoPass.Max {
		t.Fatalf("%d tebakan password sudo diteruskan dalam satu ledakan (batas %d): %v", n, core.SudoPass.Max, codes)
	}
}

// Galat yang terjadi sebelum sudo memeriksa password tidak membuktikan passwordnya benar, jadi tidak boleh mengosongkan hitungan salah.
func TestSudoFailuresSurviveAnUnrelatedError(t *testing.T) {
	resetSudoLimiter()
	defer resetSudoLimiter()
	o := testenv.NewOpsEnv(t, `case "$line" in salah) exit 3;; esac; echo "lab: galat lain" >&2; exit 1`)
	o.Stepup()
	for i := 0; i < core.SudoPass.Max-1; i++ {
		o.Post("/api/doh/on", `{"password":"salah","provider":"cloudflare"}`)
	}
	o.Post("/api/doh/on", `{"password":"apa-saja","provider":"cloudflare"}`)
	o.Post("/api/doh/on", `{"password":"salah","provider":"cloudflare"}`)
	if c, _ := o.Post("/api/doh/on", `{"password":"salah","provider":"cloudflare"}`); c != 429 {
		t.Fatalf("5 password salah harus mengunci walau ada galat lain di sela-selanya: %d", c)
	}
}

// Penguncian tidak boleh menjadi alat untuk mengunci pemiliknya: 5 tebakan per 15 menit dari satu perangkat lain tidak menghalangi login
// yang benar dari perangkat pemilik.
func TestGuessesFromOneDeviceDoNotLockTheOwnerOut(t *testing.T) {
	e := testenv.NewEnv(t)
	for i := 0; i < core.MaxPerIP+2; i++ {
		doFrom(e.App, "100.64.0.66", "/api/auth/login", wrongLogin, "")
	}
	if w := doFrom(e.App, "100.64.0.66", "/api/auth/login", testenv.LoginBody, ""); w.Code != 429 {
		t.Fatalf("perangkat yang menebak harus terkunci: %d", w.Code)
	}
	if w := doFrom(e.App, "100.64.0.7", "/api/auth/login", testenv.LoginBody, ""); w.Code != 200 {
		t.Fatalf("pemilik dari perangkat lain ikut terkunci: %d", w.Code)
	}
}

// Nama login adalah isian bebas. Nama yang meniru bentuk kunci penghitung tidak boleh mengunci perangkat pemiliknya.
func TestCraftedLoginNameCannotLockTheOwnersDevice(t *testing.T) {
	e := testenv.NewEnv(t)
	for i := 0; i < core.MaxPerUser; i++ {
		for _, name := range []string{"admin|100.64.0.7", "a:admin", "|100.64.0.7"} {
			doFrom(e.App, "100.64.0."+strconv.Itoa(60+i), "/api/auth/login", `{"name":"`+name+`","password":"salah-salah-salah"}`, "")
		}
	}
	if w := doFrom(e.App, "100.64.0.7", "/api/auth/login", testenv.LoginBody, ""); w.Code != 200 {
		t.Fatalf("nama buatan mengunci pemilik: %d", w.Code)
	}
}

// Penerima webhook terbuka untuk internet bila pemilik memasang tunnel, dan semua pengirimnya bisa tampak dari 127.0.0.1.
func TestForgedWebhooksDoNotLockTheLoginForm(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	testenv.SetupHook(t, o)
	burst(4*core.MaxPerIP, func() *httptest.ResponseRecorder {
		return o.Hook("demo", `{}`, "sha256=palsu", "push", "", "127.0.0.1")
	})
	if w := doFrom(o.App, "127.0.0.1", "/api/auth/login", testenv.LoginBody, ""); w.Code != 200 {
		t.Fatalf("webhook palsu mengunci form masuk: %d", w.Code)
	}
}

// Tebakan dari banyak IP tetap dibatasi per akun, tetapi perangkat tepercaya punya hitungannya sendiri.
func TestDistributedGuessesAreCappedButTrustedDeviceStillWorks(t *testing.T) {
	e := testenv.NewEnv(t)
	_, _, trust := e.TrustLogin(true)
	tried := 0
	for ip := 1; ip <= 12; ip++ {
		for i := 0; i < core.MaxPerUser; i++ {
			if doFrom(e.App, "100.64.1."+strconv.Itoa(ip), "/api/auth/login", wrongLogin, "").Code == 401 {
				tried++
			}
		}
	}
	if tried != core.MaxPerUserAll {
		t.Fatalf("%d tebakan dari 12 IP dievaluasi, batas per akun %d", tried, core.MaxPerUserAll)
	}
	if w := doFrom(e.App, "100.64.0.7", "/api/auth/login", testenv.LoginBody, ""); w.Code != 429 {
		t.Fatalf("perangkat tak dikenal saat akun penuh: %d", w.Code)
	}
	w := doFrom(e.App, "100.64.0.7", "/api/auth/login", testenv.LoginBody, trust)
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"trusted":true`) {
		t.Fatalf("perangkat tepercaya harus tetap bisa masuk: %d %s", w.Code, w.Body)
	}
	// Cookie perangkat tepercaya bukan jalan menebak tanpa batas.
	tried, trust = 0, testenv.TrustOf(w)
	for i := 0; i < 3*core.MaxPerUser; i++ {
		if doFrom(e.App, "100.64.0.7", "/api/auth/login", wrongLogin, trust).Code == 401 {
			tried++
		}
	}
	if tried != core.MaxPerUser {
		t.Fatalf("%d tebakan dengan cookie perangkat tepercaya, batas %d", tried, core.MaxPerUser)
	}
}

func TestLoginGuessesDoNotBlockAnActiveSession(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	for i := 0; i < core.MaxPerIP+2; i++ {
		o.Do("POST", "/api/auth/login", wrongLogin, "", "", nil) // IP yang sama dengan pemilik
	}
	if w := o.Do("POST", "/api/auth/stepup", `{"password":"kata-sandi-panjang-123"}`, o.Cookie, o.Csrf, nil); w.Code != 200 {
		t.Fatalf("tebakan login orang lain mengunci step-up pemilik sesi: %d", w.Code)
	}
}

// Kode 2FA hanya 6 digit dan penebaknya sudah memegang kata sandi: batasnya berlaku untuk semua IP sekaligus.
func TestTOTPGuessLimitSpansAllIPs(t *testing.T) {
	e := testenv.NewEnv(t)
	tried := 0
	for ip := 1; ip <= 4; ip++ {
		w1 := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil)
		if w1.Code != 200 {
			t.Fatalf("kata sandi benar harus sampai ke tahap kode: %d", w1.Code)
		}
		for i := 0; i < 4; i++ {
			r := httptest.NewRequest("POST", "/api/auth/totp", strings.NewReader(`{"code":"000000"}`))
			r.RemoteAddr = "100.64.2." + strconv.Itoa(ip) + ":1"
			r.Header.Set("Cookie", core.CookieName+"="+testenv.CookieOf(w1))
			r.Header.Set("X-CSRF-Token", testenv.CsrfOf(w1))
			w := httptest.NewRecorder()
			server.Handler(e.App).ServeHTTP(w, r)
			if w.Code == 401 {
				tried++
			}
		}
	}
	if tried != core.MaxPerUser {
		t.Fatalf("%d tebakan kode 2FA dievaluasi dari 4 IP, batas %d", tried, core.MaxPerUser)
	}
}

// Skrip dengan token kedaluwarsa yang terus mencoba tidak boleh mengunci form masuk dari komputer yang sama.
func TestExpiredTokenDoesNotLockLoginFromTheSameComputer(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	for i := 0; i < core.MaxPerIP+1; i++ {
		o.Bearer("GET", "/api/me", "", "mpt_token-kedaluwarsa-yang-panjang")
	}
	if w := o.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil); w.Code != 200 {
		t.Fatalf("token salah mengunci login dari IP yang sama: %d", w.Code)
	}
}

// Penolakan saat terkunci tidak memakan jatah, jadi tanpa batas tersendiri siapa pun di tailnet bisa membanjiri jejak audit.
func TestLockedLoginsDoNotFloodTheAuditLog(t *testing.T) {
	e := testenv.NewEnv(t)
	for i := 0; i < 60; i++ {
		e.Do("POST", "/api/auth/login", wrongLogin, "", "", nil)
	}
	if n := countAudit(e.App, "login_locked"); n == 0 || n > core.MaxPerUser {
		t.Fatalf("%d baris login_locked dari satu IP dalam satu jendela, harus 1-%d", n, core.MaxPerUser)
	}
	e.Now = e.Now.Add(core.LockWindow + time.Second)
	for i := 0; i < 8; i++ {
		e.Do("POST", "/api/auth/login", wrongLogin, "", "", nil)
	}
	if n := countAudit(e.App, "login_locked"); n <= core.MaxPerUser {
		t.Fatal("jendela berikutnya harus tercatat lagi")
	}
}

// `panel user passwd` di Mac adalah jalan keluar pemilik yang terkunci, jadi harus sekaligus membuka kuncinya.
func TestNewPasswordClearsTheLockout(t *testing.T) {
	e := testenv.NewEnv(t)
	for ip := 1; ip <= 5; ip++ {
		for i := 0; i < core.MaxPerUser; i++ {
			doFrom(e.App, "100.64.0.1"+strconv.Itoa(ip), "/api/auth/login", wrongLogin, "")
		}
	}
	if w := doFrom(e.App, "100.64.0.11", "/api/auth/login", testenv.LoginBody, ""); w.Code != 429 {
		t.Fatalf("prasyarat: harus terkunci, dapat %d", w.Code)
	}
	u := e.App.Store.GetUser("admin")
	if err := e.App.Store.SetPassword(u.ID, crypto.HashPassword("kata-sandi-baru-456"), ""); err != nil {
		t.Fatal(err)
	}
	if w := doFrom(e.App, "100.64.0.11", "/api/auth/login", `{"name":"admin","password":"kata-sandi-baru-456"}`, ""); w.Code != 200 {
		t.Fatalf("setelah kata sandi diganti harus langsung bisa masuk: %d", w.Code)
	}
}

// Skrip dengan token kedaluwarsa tidak boleh mematikan skrip lain yang tokennya sah, dan tidak boleh membanjiri audit.
func TestBadTokensNeitherLockGoodOnesNorFloodTheAudit(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	good, _ := o.MkToken("read")
	codes := burst(4*core.MaxPerIP, func() *httptest.ResponseRecorder {
		return o.Do("GET", "/api/me", "", "", "", map[string]string{"Authorization": "Bearer mpt_token-kedaluwarsa-yang-panjang"})
	})
	if codes[401] != 3*core.MaxPerIP || codes[429] != core.MaxPerIP {
		t.Fatalf("batas token salah per IP %d: %v", 3*core.MaxPerIP, codes)
	}
	if n := countAudit(o.App, "token_fail"); n != 3*core.MaxPerIP {
		t.Fatalf("%d baris token_fail", n)
	}
	if c, _ := o.Bearer("GET", "/api/me", "", good); c != 200 {
		t.Fatalf("token sah ikut terkunci: %d", c)
	}
}
