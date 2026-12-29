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

// burst sends n identical requests at the same time and counts the responses per status code.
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

// doFrom sends a request from one tailnet address; trust = the trusted device cookie ("" = none).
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

// The lockout (5 attempts per account) must still hold when attempts arrive at the same time: the lockout check and the recording of the failure are one step.
// Otherwise all requests of one burst pass the check before the first failure is recorded, and a 6-digit TOTP code can be guessed hundreds of times per window.
func TestLockoutHoldsUnderParallelTOTPGuesses(t *testing.T) {
	e := testenv.NewEnv(t)
	w1 := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil)
	c, cs := testenv.CookieOf(w1), testenv.CsrfOf(w1)
	if c == "" {
		t.Fatalf("the password step of the login failed: %d", w1.Code)
	}
	codes := burst(120, func() *httptest.ResponseRecorder {
		return e.Do("POST", "/api/auth/totp", `{"code":"000000"}`, c, cs, nil)
	})
	if codes[401] > core.MaxPerUser {
		t.Fatalf("%d TOTP guesses were evaluated in one burst (limit %d per window): %v", codes[401], core.MaxPerUser, codes)
	}
	if codes[401]+codes[429] != 120 {
		t.Fatalf("unexpected responses: %v", codes)
	}
}

func TestLockoutHoldsUnderParallelStepUpGuesses(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	codes := burst(8, func() *httptest.ResponseRecorder {
		return o.Do("POST", "/api/auth/stepup", `{"password":"salah-salah-salah"}`, o.Cookie, o.Csrf, nil)
	})
	if codes[400] > core.MaxPerUser {
		t.Fatalf("%d step-up password guesses were evaluated in one burst (limit %d): %v", codes[400], core.MaxPerUser, codes)
	}
}

func TestLockoutHoldsUnderParallelLoginGuesses(t *testing.T) {
	e := testenv.NewEnv(t)
	codes := burst(8, func() *httptest.ResponseRecorder {
		return e.Do("POST", "/api/auth/login", wrongLogin, "", "", nil)
	})
	if codes[401] > core.MaxPerUser {
		t.Fatalf("%d password guesses were evaluated in one burst (limit %d): %v", codes[401], core.MaxPerUser, codes)
	}
}

// The sudo password = the login password of the Mac, so guessing it through the panel means guessing the way to root.
func TestLockoutHoldsUnderParallelSudoGuesses(t *testing.T) {
	resetSudoLimiter()
	defer resetSudoLimiter()
	o := testenv.NewOpsEnv(t, "sleep 0.3; exit 3") // sudo holds back its answer for a few seconds after a wrong password
	o.Stepup()
	codes := burst(20, func() *httptest.ResponseRecorder {
		return o.Do("POST", "/api/warp/uninstall", `{"password":"salah"}`, o.Cookie, o.Csrf, nil)
	})
	if n := strings.Count(o.Calls(), "[warp][uninstall]"); n > core.SudoPass.Max || codes[403] > core.SudoPass.Max {
		t.Fatalf("%d sudo password guesses were passed on in one burst (limit %d): %v", n, core.SudoPass.Max, codes)
	}
}

// Installing the firewall helper uses the same limiter, so it must go through the same path (a.RunSudo), not a copy of its own.
func TestFirewallInstallSharesTheParallelSudoLimit(t *testing.T) {
	resetSudoLimiter()
	defer resetSudoLimiter()
	o := testenv.NewOpsEnv(t, "sleep 0.3; exit 3")
	o.Stepup()
	codes := burst(20, func() *httptest.ResponseRecorder {
		return o.Do("POST", "/api/firewall/install", `{"password":"salah"}`, o.Cookie, o.Csrf, nil)
	})
	if n := strings.Count(o.Calls(), "[firewall][install]"); n > core.SudoPass.Max {
		t.Fatalf("%d sudo password guesses were passed on in one burst (limit %d): %v", n, core.SudoPass.Max, codes)
	}
}

// An error that happens before sudo checks the password does not prove that the password was right, so it must not clear the count of wrong ones.
func TestSudoFailuresSurviveAnUnrelatedError(t *testing.T) {
	resetSudoLimiter()
	defer resetSudoLimiter()
	o := testenv.NewOpsEnv(t, `case "$line" in salah) exit 3;; esac; echo "macpanel: galat lain" >&2; exit 1`)
	o.Stepup()
	for i := 0; i < core.SudoPass.Max-1; i++ {
		o.Post("/api/doh/on", `{"password":"salah","provider":"cloudflare"}`)
	}
	o.Post("/api/doh/on", `{"password":"apa-saja","provider":"cloudflare"}`)
	o.Post("/api/doh/on", `{"password":"salah","provider":"cloudflare"}`)
	if c, _ := o.Post("/api/doh/on", `{"password":"salah","provider":"cloudflare"}`); c != 429 {
		t.Fatalf("5 wrong passwords should lock out even with other errors in between: %d", c)
	}
}

// The lockout must not become a tool to lock out the owner: 5 guesses per 15 minutes from another device do not block a correct login from the owner's device.
func TestGuessesFromOneDeviceDoNotLockTheOwnerOut(t *testing.T) {
	e := testenv.NewEnv(t)
	for i := 0; i < core.MaxPerIP+2; i++ {
		doFrom(e.App, "100.64.0.66", "/api/auth/login", wrongLogin, "")
	}
	if w := doFrom(e.App, "100.64.0.66", "/api/auth/login", testenv.LoginBody, ""); w.Code != 429 {
		t.Fatalf("the guessing device should be locked out: %d", w.Code)
	}
	if w := doFrom(e.App, "100.64.0.7", "/api/auth/login", testenv.LoginBody, ""); w.Code != 200 {
		t.Fatalf("the owner on another device was locked out too: %d", w.Code)
	}
}

// The login name is a free-form field. A name that imitates the shape of a counter key must not lock out the owner's device.
func TestCraftedLoginNameCannotLockTheOwnersDevice(t *testing.T) {
	e := testenv.NewEnv(t)
	for i := 0; i < core.MaxPerUser; i++ {
		for _, name := range []string{"admin|100.64.0.7", "a:admin", "|100.64.0.7"} {
			doFrom(e.App, "100.64.0."+strconv.Itoa(60+i), "/api/auth/login", `{"name":"`+name+`","password":"salah-salah-salah"}`, "")
		}
	}
	if w := doFrom(e.App, "100.64.0.7", "/api/auth/login", testenv.LoginBody, ""); w.Code != 200 {
		t.Fatalf("a crafted name locks out the owner: %d", w.Code)
	}
}

// The webhook receiver is open to the internet when a tunnel is set up, and all its senders can appear to come from 127.0.0.1.
func TestForgedWebhooksDoNotLockTheLoginForm(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	testenv.SetupHook(t, o)
	burst(4*core.MaxPerIP, func() *httptest.ResponseRecorder {
		return o.Hook("demo", `{}`, "sha256=palsu", "push", "", "127.0.0.1")
	})
	if w := doFrom(o.App, "127.0.0.1", "/api/auth/login", testenv.LoginBody, ""); w.Code != 200 {
		t.Fatalf("forged webhooks lock the login form: %d", w.Code)
	}
}

// Guesses from many IPs are still limited per account, but a trusted device has a count of its own.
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
		t.Fatalf("%d guesses from 12 IPs were evaluated, limit per account %d", tried, core.MaxPerUserAll)
	}
	if w := doFrom(e.App, "100.64.0.7", "/api/auth/login", testenv.LoginBody, ""); w.Code != 429 {
		t.Fatalf("unknown device while the account is at its limit: %d", w.Code)
	}
	w := doFrom(e.App, "100.64.0.7", "/api/auth/login", testenv.LoginBody, trust)
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"trusted":true`) {
		t.Fatalf("a trusted device should still be able to log in: %d %s", w.Code, w.Body)
	}
	// The trusted device cookie is not a way to guess without a limit.
	tried, trust = 0, testenv.TrustOf(w)
	for i := 0; i < 3*core.MaxPerUser; i++ {
		if doFrom(e.App, "100.64.0.7", "/api/auth/login", wrongLogin, trust).Code == 401 {
			tried++
		}
	}
	if tried != core.MaxPerUser {
		t.Fatalf("%d guesses with the trusted device cookie, limit %d", tried, core.MaxPerUser)
	}
}

func TestLoginGuessesDoNotBlockAnActiveSession(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	for i := 0; i < core.MaxPerIP+2; i++ {
		o.Do("POST", "/api/auth/login", wrongLogin, "", "", nil) // the same IP as the owner
	}
	if w := o.Do("POST", "/api/auth/stepup", `{"password":"kata-sandi-panjang-123"}`, o.Cookie, o.Csrf, nil); w.Code != 200 {
		t.Fatalf("login guesses by someone else lock the step-up of the session owner: %d", w.Code)
	}
}

// A 2FA code has only 6 digits and whoever guesses it already holds the password: the limit applies to all IPs together.
func TestTOTPGuessLimitSpansAllIPs(t *testing.T) {
	e := testenv.NewEnv(t)
	tried := 0
	for ip := 1; ip <= 4; ip++ {
		w1 := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil)
		if w1.Code != 200 {
			t.Fatalf("the correct password should get to the code step: %d", w1.Code)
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
		t.Fatalf("%d 2FA code guesses were evaluated from 4 IPs, limit %d", tried, core.MaxPerUser)
	}
}

// A script with an expired token that keeps trying must not lock the login form for the same computer.
func TestExpiredTokenDoesNotLockLoginFromTheSameComputer(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	for i := 0; i < core.MaxPerIP+1; i++ {
		o.Bearer("GET", "/api/me", "", "mpt_token-kedaluwarsa-yang-panjang")
	}
	if w := o.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil); w.Code != 200 {
		t.Fatalf("wrong tokens lock the login from the same IP: %d", w.Code)
	}
}

// A refusal while locked out uses no quota, so without a limit of its own anyone on the tailnet could flood the audit trail.
func TestLockedLoginsDoNotFloodTheAuditLog(t *testing.T) {
	e := testenv.NewEnv(t)
	for i := 0; i < 60; i++ {
		e.Do("POST", "/api/auth/login", wrongLogin, "", "", nil)
	}
	if n := countAudit(e.App, "login_locked"); n == 0 || n > core.MaxPerUser {
		t.Fatalf("%d login_locked rows from one IP in one window, should be 1-%d", n, core.MaxPerUser)
	}
	e.Advance(core.LockWindow + time.Second)
	for i := 0; i < 8; i++ {
		e.Do("POST", "/api/auth/login", wrongLogin, "", "", nil)
	}
	if n := countAudit(e.App, "login_locked"); n <= core.MaxPerUser {
		t.Fatal("the next window should be recorded again")
	}
}

// `panel user passwd` on the Mac is the way out for an owner who is locked out, so it must lift the lockout as well.
func TestNewPasswordClearsTheLockout(t *testing.T) {
	e := testenv.NewEnv(t)
	for ip := 1; ip <= 5; ip++ {
		for i := 0; i < core.MaxPerUser; i++ {
			doFrom(e.App, "100.64.0.1"+strconv.Itoa(ip), "/api/auth/login", wrongLogin, "")
		}
	}
	if w := doFrom(e.App, "100.64.0.11", "/api/auth/login", testenv.LoginBody, ""); w.Code != 429 {
		t.Fatalf("precondition: should be locked out, got %d", w.Code)
	}
	u := e.App.Store.GetUser("admin")
	if err := e.App.Store.SetPassword(u.ID, crypto.HashPassword("kata-sandi-baru-456"), ""); err != nil {
		t.Fatal(err)
	}
	if w := doFrom(e.App, "100.64.0.11", "/api/auth/login", `{"name":"admin","password":"kata-sandi-baru-456"}`, ""); w.Code != 200 {
		t.Fatalf("login should work right after the password change: %d", w.Code)
	}
}

// A script with an expired token must not stop other scripts whose token is valid, and must not flood the audit.
func TestBadTokensNeitherLockGoodOnesNorFloodTheAudit(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	good, _ := o.MkToken("read")
	codes := burst(4*core.MaxPerIP, func() *httptest.ResponseRecorder {
		return o.Do("GET", "/api/me", "", "", "", map[string]string{"Authorization": "Bearer mpt_token-kedaluwarsa-yang-panjang"})
	})
	if codes[401] != 3*core.MaxPerIP || codes[429] != core.MaxPerIP {
		t.Fatalf("limit of wrong tokens per IP %d: %v", 3*core.MaxPerIP, codes)
	}
	if n := countAudit(o.App, "token_fail"); n != 3*core.MaxPerIP {
		t.Fatalf("%d token_fail rows", n)
	}
	if c, _ := o.Bearer("GET", "/api/me", "", good); c != 200 {
		t.Fatalf("a valid token was locked out too: %d", c)
	}
}

// The activity log uses the same word as the rest of the panel. The UI translates the old word too, for records that are already in the database.
func TestSudoRefusalsAreLoggedInPlainWords(t *testing.T) {
	resetSudoLimiter()
	defer resetSudoLimiter()
	o := testenv.NewOpsEnv(t, "exit 3")
	o.Stepup()
	for range core.SudoPass.Max + 1 {
		o.Post("/api/doh/on", `{"password":"salah","provider":"cloudflare"}`)
	}
	log := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String()
	for _, want := range []string{"kata sandi salah", "diblokir sementara: terlalu banyak kata sandi salah"} {
		if !strings.Contains(log, want) {
			t.Errorf("not in the activity log: %q", want)
		}
	}
	if strings.Contains(log, "password salah") {
		t.Error("the activity log still says \"password salah\"")
	}
}
