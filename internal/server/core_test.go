package server_test

import (
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestProbeOnlyLoopbackAddr(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	a := server.NewApp(o.App.Store, o.App.Key, core.Config{})
	if a.ProbeAddr != "127.0.0.1:443" {
		t.Fatalf("the check address should be loopback: %s", a.ProbeAddr)
	}
}

// /opt/homebrew/bin/lab may belong to another program (Homebrew has a formula `lab` for GitLab); the panel must not run it.
func TestPanelRunsTheLabOfItsOwnFolder(t *testing.T) {
	t.Setenv("MACPANEL_HOME", "/srv/panel-lain")
	a := server.NewApp(testenv.NewEnv(t).App.Store, testenv.TestKey, core.Config{})
	if a.LabBin != "/srv/panel-lain/server/scripts/lab" {
		t.Fatalf("whose lab does the panel call? %s", a.LabBin)
	}
}

func TestOutputCap(t *testing.T) {
	o := testenv.NewOpsEnv(t, `head -c 600000 /dev/zero | tr '\0' 'a'`)
	r := o.App.RunLab([]string{"x", "y"}, "")
	if len(r.Out) > core.MaxOutput+10 {
		t.Fatalf("the output is not limited: %d", len(r.Out))
	}
}

func TestEnvIsCleared(t *testing.T) {
	o := testenv.NewOpsEnv(t, `echo "SECRET_TEST=${SECRET_TEST:-kosong} HOME=$HOME"`)
	os.Setenv("SECRET_TEST", "bocor")
	defer os.Unsetenv("SECRET_TEST")
	r := o.App.RunLab([]string{"x", "y"}, "")
	if strings.Contains(r.Out, "bocor") || !strings.Contains(r.Out, "kosong") {
		t.Fatalf("the env of the parent leaks to the child: %s", r.Out)
	}
}

func TestLoginFlowAndHeaders(t *testing.T) {
	e := testenv.NewEnv(t)
	c, cs, w := e.Login(e.Code(0))
	if w.Code != 200 || c == "" || cs == "" {
		t.Fatalf("the full login failed: %d", w.Code)
	}
	for _, h := range []string{"Content-Security-Policy", "X-Frame-Options", "Cache-Control"} {
		if w.Header().Get(h) == "" {
			t.Errorf("the header %s is missing", h)
		}
	}
	sc := w.Header().Get("Set-Cookie")
	for _, f := range []string{"HttpOnly", "Secure", "SameSite=Strict", core.CookieName} {
		if !strings.Contains(sc, f) {
			t.Errorf("cookie without %s: %s", f, sc)
		}
	}
	if m := e.Do("GET", "/api/me", "", c, "", nil); m.Code != 200 {
		t.Fatalf("/api/me: %d", m.Code)
	}
}

func TestLockout(t *testing.T) {
	e := testenv.NewEnv(t)
	for i := 0; i < core.MaxPerUser; i++ {
		if w := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"salah-salah-salah"}`, "", "", nil); w.Code != 401 {
			t.Fatalf("attempt %d: %d", i, w.Code)
		}
	}
	if w := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"kata-sandi-panjang-123"}`, "", "", nil); w.Code != 429 {
		t.Fatalf("the CORRECT password while locked out should give 429, got %d", w.Code)
	}
	e.Advance(core.LockWindow + time.Second)
	if w := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"kata-sandi-panjang-123"}`, "", "", nil); w.Code != 200 {
		t.Fatalf("login should work once the window has passed: %d", w.Code)
	}
}

func TestLockoutCannotBeBypassedWithForwardedHeader(t *testing.T) {
	e := testenv.NewEnv(t)
	for i := 0; i < core.MaxPerIP; i++ {
		// a different name each time, plus a forged XFF from a non-loopback client, which must be ignored
		e.Do("POST", "/api/auth/login", `{"name":"u`+string(rune('a'+i))+`","password":"x"}`, "", "", map[string]string{"X-Forwarded-For": "10.9.9." + string(rune('1'+i))})
	}
	if w := e.Do("POST", "/api/auth/login", `{"name":"lain","password":"x"}`, "", "", map[string]string{"X-Forwarded-For": "1.2.3.4"}); w.Code != 429 {
		t.Fatalf("the per-IP lockout can be bypassed through XFF: %d", w.Code)
	}
}

func TestClientIPTrustsOnlyLoopbackProxy(t *testing.T) {
	a := server.NewApp(testenv.NewEnv(t).App.Store, testenv.TestKey, core.Config{})
	r := httptest.NewRequest("GET", "/", nil)
	r.RemoteAddr = "127.0.0.1:1"
	r.Header.Set("X-Forwarded-For", "6.6.6.6, 100.1.2.3")
	if ip := a.ClientIP(r); ip != "100.1.2.3" {
		t.Fatalf("should be the last value (from nginx): %s", ip)
	}
	r.RemoteAddr = "192.168.0.9:1"
	if ip := a.ClientIP(r); ip != "192.168.0.9" {
		t.Fatalf("XFF from a non-loopback address should be ignored: %s", ip)
	}
}

func TestLargeConfigSavePasses8KBLimit(t *testing.T) {
	o := testenv.NewOpsEnv(t, "echo ok")
	big := strings.Repeat("# komentar panjang untuk menguji batas ukuran body\n", 400) // ~20 KB
	body := `{"content":` + testenv.JsonStr(big) + `,"sha":"x"}`
	if len(body) < 9000 {
		t.Fatal("the test is not large enough")
	}
	os.MkdirAll(o.App.SitesDir, 0o755)
	os.WriteFile(o.App.SiteFile("tesbesar"), []byte("server { }\n"), 0o644) // the site must exist, otherwise 404 comes before the body is read
	o.Stepup()                                                              // without it the route answers 403 before reading the body and nothing is tested
	c, b := o.Post("/api/sites/tesbesar/config", body)
	if c != 409 { // gets as far as the sha check (409), is not rejected for its size (413)
		t.Fatalf("a body of ~20KB does not reach validation: %d %s", c, b)
	}
}
