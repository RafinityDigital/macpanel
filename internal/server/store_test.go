package server_test

import (
	"database/sql"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/auth"
	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/databases"
	"github.com/RafinityDigital/macpanel/internal/settings"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/system"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestServiceActionGuards(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	before := o.Calls()
	for _, p := range []string{"/api/services/panel/stop", "/api/services/dnsmasq/restart", "/api/services/redis/kill", "/api/services/RE/start", "/api/services/-x/start", "/api/services/redis;id/start", "/api/services/a..b/start"} {
		if c, b := o.Post(p, `{}`); c != 400 && c != 404 {
			t.Errorf("%s -> %d %s", p, c, b)
		}
	}
	o.Stepup()
	for _, p := range []string{"/api/services/panel/stop", "/api/services/dnsmasq/restart", "/api/services/redis/kill", "/api/services/-x/start"} {
		if c, _ := o.Post(p, `{}`); c != 400 {
			t.Errorf("(after step-up) %s should return 400: %d", p, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	o.Advance(store.StepupTTL + time.Second)
	if c, _ := o.Post("/api/services/redis/stop", `{}`); c != 403 {
		t.Fatalf("stop without step-up: %d", c)
	}
	if c, _ := o.Post("/api/services/redis/restart", `{}`); c != 403 {
		t.Fatalf("restart without step-up: %d", c)
	}
	if c, _ := o.Post("/api/services/redis/start", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[service][start][redis]") {
		t.Fatalf("start should not need step-up: %d %s", c, o.Calls())
	}
	o.Stepup()
	if c, _ := o.Post("/api/services/redis/stop", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[service][stop][redis]") {
		t.Fatalf("stop: %d", c)
	}
}

func TestAppInstallRemoveGuards(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	for _, id := range []string{"nginx", "redis", "mysql", "x;y", "../x", "memcached2"} {
		if c, _ := o.Post("/api/apps/"+id+"/install", `{}`); c != 400 && c != 404 && c != 307 {
			t.Errorf("install %s -> %d", id, c)
		}
	}
	o.Stepup()
	for _, id := range []string{"nginx", "redis", "postgresql"} {
		if c, _ := o.Post("/api/apps/"+id+"/remove", `{"confirm":"`+id+`"}`); c != 400 {
			t.Errorf("remove %s (not optional) should return 400: %d", id, c)
		}
	}
	if strings.Contains(o.Calls(), "[app]") {
		t.Fatalf("lab terpanggil: %s", o.Calls())
	}
	c, b := o.Post("/api/apps/memcached/install", `{}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[app][install][memcached]") {
		t.Fatalf("%s", o.Calls())
	}
	if c, _ := o.Post("/api/apps/memcached/remove", `{"confirm":"salah"}`); c != 400 {
		t.Fatalf("confirmation: %d", c)
	}
	o.Advance(store.StepupTTL + time.Second)
	if c, _ := o.Post("/api/apps/memcached/remove", `{"confirm":"memcached"}`); c != 403 {
		t.Fatalf("remove without step-up: %d", c)
	}
	o.Stepup()
	c, b = o.Post("/api/apps/memcached/remove", `{"confirm":"memcached"}`)
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[app][remove][memcached]") {
		t.Fatalf("%s", o.Calls())
	}
}

func TestSiteToggleGuards(t *testing.T) {
	o := testenv.NewAppsEnv(t)
	before := o.Calls()
	for _, p := range []string{"/api/sites/home/disable", "/api/sites/panel/disable", "/api/sites/db/enable", "/api/sites/demo/delete", "/api/sites/Demo/disable", "/api/sites/-x/disable", "/api/sites/de;mo/disable"} {
		if c, b := o.Post(p, `{}`); c != 400 && c != 404 {
			t.Errorf("%s -> %d %s", p, c, b)
		}
	}
	o.Stepup()
	for _, p := range []string{"/api/sites/home/disable", "/api/sites/panel/enable", "/api/sites/demo/delete"} {
		if c, _ := o.Post(p, `{}`); c != 400 {
			t.Errorf("(step-up active) %s should return 400: %d", p, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	o.Advance(store.StepupTTL + time.Second)
	if c, _ := o.Post("/api/sites/demo/disable", `{}`); c != 403 {
		t.Fatalf("disable without step-up: %d", c)
	}
	if c, _ := o.Post("/api/sites/demo/enable", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[site][enable][demo]") {
		t.Fatalf("enable should not need step-up: %d %s", c, o.Calls())
	}
	o.Stepup()
	if c, _ := o.Post("/api/sites/demo/disable", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[site][disable][demo]") {
		t.Fatalf("disable: %d", c)
	}
}

func TestCollectorRatesCounterResetAndNullOnFailure(t *testing.T) {
	o := testenv.NewOpsEnv(t, "echo ok")
	var calls []string
	net, cpuFail := testenv.NetText(1000, 500), false
	c := system.NewCollector(o.App)
	c.Runner = testenv.FakeRunner(t, &net, &cpuFail, &calls)
	c.Disk = func() (uint64, uint64) { return 1000, 250 }
	t0 := time.Unix(1_800_000_000, 0)

	c.Sample(t0) // first sample: no rate yet
	if n := len(o.App.Store.NetSeries(0, 30)); n != 0 {
		t.Fatalf("the first sample must not have a rate: %d", n)
	}
	net = testenv.NetText(4000, 2000) // +3000 rx, +1500 tx in 30 s
	c.Sample(t0.Add(30 * time.Second))
	ns := o.App.Store.NetSeries(0, 30)
	if len(ns) != 1 || ns[0].Iface != "en1" || ns[0].RX[0][1] != 100 || ns[0].TX[0][1] != 50 || ns[0].TotalRX != 3000 || ns[0].TotalTX != 1500 {
		t.Fatalf("wrong rate (should be 100 B/s and 50 B/s): %+v", ns)
	}
	if ns[0].Label != "LAN (en1)" {
		t.Fatal(ns[0].Label)
	}
	net = testenv.NetText(10, 10) // counter reset (reboot): not a negative or huge rate
	c.Sample(t0.Add(60 * time.Second))
	ns = o.App.Store.NetSeries(0, 30)
	if len(ns[0].RX) != 1 {
		t.Fatalf("a counter reset must not add a point: %+v", ns[0].RX)
	}
	cpuFail = true // CPU read failed: NULL, not 0
	c.Sample(t0.Add(90 * time.Second))
	cpu, mem, disk, load := o.App.Store.Series(0, 30)
	if len(cpu) != 3 || len(mem) != 4 {
		t.Fatalf("cpu should have 3 points (1 failed), mem 4: cpu=%d mem=%d", len(cpu), len(mem))
	}
	if cpu[0][1] != 10 || mem[0][1] != 45 || disk[0][1] != 75 || load[0][1] != 1 {
		t.Fatalf("values: cpu=%v mem=%v disk=%v load=%v", cpu[0], mem[0], disk[0], load[0])
	}
	for _, n := range calls {
		if !strings.HasPrefix(n, "/usr/") && !strings.HasPrefix(n, "/bin/") {
			t.Fatalf("only absolute system paths may be called: %s", n)
		}
	}
}

func TestSeriesBucketsAndPrune(t *testing.T) {
	o := testenv.NewOpsEnv(t, "echo ok")
	st := o.App.Store
	for i := int64(0); i < 10; i++ {
		st.AddSample(1000+i*30, float64(i*10), 50, 40, 1, true, true)
	}
	cpu, _, _, _ := st.Series(0, 300) // 10 points x 30 s = 300 s -> 1-2 buckets
	if len(cpu) < 1 || len(cpu) > 2 {
		t.Fatalf("bucket 300: %v", cpu)
	}
	raw, _, _, _ := st.Series(0, 30)
	if len(raw) != 10 {
		t.Fatalf("raw: %d", len(raw))
	}
	if only, _, _, _ := st.Series(1000+5*30, 30); len(only) != 5 {
		t.Fatalf("filter since: %d", len(only))
	}
	st.PruneMetrics(1000 + 5*30)
	if after, _, _, _ := st.Series(0, 30); len(after) != 5 {
		t.Fatalf("prune: %d", len(after))
	}
}

func TestMetricsAPIValidationAndShape(t *testing.T) {
	o := testenv.NewOpsEnv(t, "echo ok")
	o.App.Store.AddSample(o.Now().Unix()-60, 10, 20, 30, 1, true, true)
	for _, bad := range []string{"range=2h", "range=", "range=999d", "range=%00", "range=1H", "range=1h%20"} {
		w := o.Do("GET", "/api/metrics?"+bad, "", o.Cookie, "", nil)
		if bad == "range=" {
			if w.Code != 200 {
				t.Errorf("an empty range should default to 24h: %d", w.Code)
			}
			continue
		}
		if w.Code != http.StatusBadRequest {
			t.Errorf("%s -> %d", bad, w.Code)
		}
	}
	// Go drops a query pair that contains ';', so it falls back to the default 24h and never reaches SQL
	if w := o.Do("GET", "/api/metrics?range=1h;x", "", o.Cookie, "", nil); w.Code != 200 || !strings.Contains(w.Body.String(), `"range":"24h"`) {
		t.Errorf("should default to 24h: %d %s", w.Code, w.Body)
	}
	w := o.Do("GET", "/api/metrics?range=1h", "", o.Cookie, "", nil)
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"cpu":[[`) || !strings.Contains(w.Body.String(), `"nets":[]`) {
		t.Fatalf("%d %s", w.Code, w.Body)
	}
}

func TestTrustedDeviceFlow(t *testing.T) {
	e := testenv.NewEnv(t)
	// box not checked: no trusted-device cookie
	if _, _, tok := e.TrustLogin(false); tok != "" {
		t.Fatal("a trusted-device cookie was set without being requested")
	}
	e.Advance(time.Minute)
	ck, cs, tok := e.TrustLogin(true)
	if tok == "" {
		t.Fatal("the trusted-device cookie was not set")
	}
	// step-up in this session, to prove that it does not carry over to the trusted session
	if w := e.Do("POST", "/api/auth/stepup", `{"password":"kata-sandi-panjang-123"}`, ck, cs, nil); w.Code != 200 {
		t.Fatalf("stepup: %d %s", w.Code, w.Body)
	}
	// next sign-in: password only
	w := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", map[string]string{"Cookie": store.TrustCookie + "=" + tok})
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"trusted":true`) {
		t.Fatalf("trusted sign-in: %d %s", w.Code, w.Body)
	}
	c2, cs2, tok2 := testenv.CookieOf(w), testenv.CsrfOf(w), testenv.TrustOf(w)
	if tok2 == "" || tok2 == tok {
		t.Fatal("the trusted-device token was not rotated")
	}
	if m := e.Do("GET", "/api/me", "", c2, "", nil); m.Code != 200 || !strings.Contains(m.Body.String(), `"stepup":false`) {
		t.Fatalf("a trusted session must not have step-up: %d %s", m.Code, m.Body)
	}
	// the old token is no longer valid; without the cookie 2FA is required
	if w := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", map[string]string{"Cookie": store.TrustCookie + "=" + tok}); strings.Contains(w.Body.String(), `"trusted"`) {
		t.Fatal("the old token is still accepted after the rotation")
	}
	if w := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil); !strings.Contains(w.Body.String(), "need_totp") {
		t.Fatalf("without the cookie, sign-in should ask for 2FA: %s", w.Body)
	}
	// a wrong password is still rejected, even with a valid cookie
	if w := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"salah-salah-salah"}`, "", "", map[string]string{"Cookie": store.TrustCookie + "=" + tok2}); w.Code != 401 {
		t.Fatalf("wrong password + valid cookie: %d", w.Code)
	}
	// list + label
	d := e.Do("GET", "/api/me/devices", "", c2, "", map[string]string{"Cookie": core.CookieName + "=" + c2 + "; " + store.TrustCookie + "=" + tok2})
	if d.Code != 200 || !strings.Contains(d.Body.String(), "Firefox di Linux") || !strings.Contains(d.Body.String(), `"current":true`) {
		t.Fatalf("device list: %d %s", d.Code, d.Body)
	}
	// expires after 30 days
	e.Advance(store.TrustTTL + time.Hour)
	if w := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", map[string]string{"Cookie": store.TrustCookie + "=" + tok2}); strings.Contains(w.Body.String(), `"trusted"`) {
		t.Fatal("an expired device is still accepted")
	}
	_ = cs2
}

func TestTrustedRevokeAndPasswordChange(t *testing.T) {
	e := testenv.NewEnv(t)
	ck, cs, tok := e.TrustLogin(true)
	both := map[string]string{"Cookie": core.CookieName + "=" + ck + "; " + store.TrustCookie + "=" + tok}
	d := e.Do("GET", "/api/me/devices", "", ck, "", both)
	var id string
	if i := strings.Index(d.Body.String(), `"id":`); i >= 0 {
		id = strings.SplitN(d.Body.String()[i+5:], ",", 2)[0]
	}
	if w := e.Do("POST", "/api/me/devices/revoke", `{"id":99999}`, ck, cs, nil); w.Code != 404 {
		t.Fatalf("revoke id asing: %d", w.Code)
	}
	if w := e.Do("POST", "/api/me/devices/revoke", `{"id":`+id+`}`, ck, cs, nil); w.Code != 200 {
		t.Fatalf("revoke: %d %s", w.Code, w.Body)
	}
	if w := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", map[string]string{"Cookie": store.TrustCookie + "=" + tok}); strings.Contains(w.Body.String(), `"trusted"`) {
		t.Fatal("a revoked device is still accepted")
	}
	// a password change revokes all of them
	e.Advance(time.Minute)
	ck, cs, tok = e.TrustLogin(true)
	if w := e.Do("POST", "/api/auth/stepup", `{"password":"kata-sandi-panjang-123"}`, ck, cs, nil); w.Code != 200 {
		t.Fatalf("stepup: %d %s", w.Code, w.Body)
	}
	if w := e.Do("POST", "/api/me/password", `{"current":"kata-sandi-panjang-123","new":"sandi-baru-yang-panjang-456"}`, ck, cs, nil); w.Code != 200 {
		t.Fatalf("password change: %d %s", w.Code, w.Body)
	}
	if w := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"sandi-baru-yang-panjang-456"}`, "", "", map[string]string{"Cookie": store.TrustCookie + "=" + tok}); strings.Contains(w.Body.String(), `"trusted"`) {
		t.Fatal("a trusted device survived the password change")
	}
}

func TestTrustedCapAndIsolation(t *testing.T) {
	e := testenv.NewEnv(t)
	var first string
	for i := 0; i < store.MaxTrusted+3; i++ {
		e.Advance(time.Minute)
		_, _, tok := e.TrustLogin(true)
		if i == 0 {
			first = tok
		}
	}
	u := e.App.Store.GetUser("admin")
	if n := len(e.App.Store.ListTrusted(u.ID, "", e.Now())); n != store.MaxTrusted {
		t.Fatalf("device limit: %d", n)
	}
	if _, ok := e.App.Store.UseTrusted(first, u.ID, e.Now()); ok {
		t.Fatal("the oldest device should have been dropped")
	}
	// a token of another user is not valid
	if _, ok := e.App.Store.UseTrusted("x", u.ID+1, e.Now()); ok {
		t.Fatal("an unknown token was accepted")
	}
	if l := auth.DeviceLabel("curl/8"); l != "Browser di perangkat tidak dikenal" {
		t.Fatalf("label: %s", l)
	}
}

func TestTrustedCookieAttrsAndOtherUser(t *testing.T) {
	e := testenv.NewEnv(t)
	w1 := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil)
	w2 := e.Do("POST", "/api/auth/totp", `{"code":"`+e.Code(0)+`","trust":true}`, testenv.CookieOf(w1), testenv.CsrfOf(w1), nil)
	var found bool
	for _, c := range w2.Result().Cookies() {
		if c.Name == store.TrustCookie {
			found = true
			if !c.HttpOnly || !c.Secure || c.SameSite != http.SameSiteStrictMode || c.Path != "/" || c.MaxAge != int(store.TrustTTL.Seconds()) {
				t.Fatalf("weak attributes on the trusted-device cookie: %+v", c)
			}
		}
	}
	if !found {
		t.Fatal("there is no trusted-device cookie")
	}
	tok := testenv.TrustOf(w2)
	// another user must not be able to use the admin's device
	enc, _ := crypto.Seal(testenv.TestKey, crypto.NewTOTPSecret())
	if err := e.App.Store.CreateUser("ani", crypto.HashPassword("sandi-ani-panjang-789"), enc, nil); err != nil {
		t.Fatal(err)
	}
	w := e.Do("POST", "/api/auth/login", `{"name":"ani","password":"sandi-ani-panjang-789"}`, "", "", map[string]string{"Cookie": store.TrustCookie + "=" + tok})
	if strings.Contains(w.Body.String(), `"trusted"`) || !strings.Contains(w.Body.String(), "need_totp") {
		t.Fatalf("the admin's cookie worked for another user: %s", w.Body)
	}
	// and cannot revoke the admin's device
	admin, ani := e.App.Store.GetUser("admin"), e.App.Store.GetUser("ani")
	rows := e.App.Store.ListTrusted(admin.ID, "", e.Now())
	if len(rows) != 1 || e.App.Store.RevokeTrusted(ani.ID, rows[0].ID) {
		t.Fatal("a user can revoke someone else's device")
	}
}

func TestRenameUser(t *testing.T) {
	e := testenv.NewEnv(t)
	_, _, tok := e.TrustLogin(true)
	enc, _ := crypto.Seal(testenv.TestKey, crypto.NewTOTPSecret())
	e.App.Store.CreateUser("ani", crypto.HashPassword("sandi-ani-panjang-789"), enc, nil)
	if e.App.Store.RenameUser("admin", "ani") || e.App.Store.RenameUser("tidakada", "baru") {
		t.Fatal("renaming to a name in use, or a user that does not exist, should fail")
	}
	if !e.App.Store.RenameUser("admin", "alexdoe") {
		t.Fatal("rename failed")
	}
	if e.App.Store.GetUser("admin") != nil || e.App.Store.GetUser("alexdoe") == nil {
		t.Fatal("the name did not change")
	}
	e.Advance(time.Minute)
	w := e.Do("POST", "/api/auth/login", `{"name":"alexdoe","password":"kata-sandi-panjang-123"}`, "", "", map[string]string{"Cookie": store.TrustCookie + "=" + tok})
	if !strings.Contains(w.Body.String(), `"trusted":true`) {
		t.Fatalf("the trusted device should stay valid: %s", w.Body)
	}
	if w := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil); w.Code != 401 {
		t.Fatalf("the old name should be rejected: %d", w.Code)
	}
}

func TestNineRouterIsOptionalAppWithSafeGuards(t *testing.T) {
	o := testenv.NewOpsEnv(t, "echo ok")
	o.Stepup()
	c, b := o.Post("/api/apps/9router/install", `{}`)
	if c != 202 {
		t.Fatalf("install 9router: %d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[app][install][9router]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	// remove: name confirmation + step-up
	if c, _ := o.Post("/api/apps/9router/remove", `{"confirm":"salah"}`); c != 400 {
		t.Fatalf("confirmation: %d", c)
	}
	o.Advance(store.StepupTTL + time.Second)
	if c, _ := o.Post("/api/apps/9router/remove", `{"confirm":"9router"}`); c != 403 {
		t.Fatalf("remove without step-up: %d", c)
	}
	// another app that is not in the catalog is still rejected
	if c, _ := o.Post("/api/apps/9router-evil/install", `{}`); c != 400 && c != 404 {
		t.Fatalf("id asing: %d", c)
	}
}

// The UI refreshes its data by itself every few seconds. That is not use: a tab left open must still end after its limit (Store.IdleTTL).
func TestPollingDoesNotKeepAnAbandonedSessionAlive(t *testing.T) {
	for _, c := range []struct {
		name  string
		touch time.Duration // time between two touches by its owner; 0 = never touched again
		alive bool
	}{{"ditinggal terbuka", 0, false}, {"disentuh tiap 20 menit", 20 * time.Minute, true}} {
		e := testenv.NewEnv(t)
		ck, _, _ := e.Login(e.Code(0))
		start, last, code := e.Now(), e.Now(), 200
		for e.Now().Sub(start) < 2*store.DefaultIdle && code == 200 {
			e.Advance(time.Minute)
			if c.touch > 0 && e.Now().Sub(last) >= c.touch {
				last = e.Now()
			}
			code = e.Do("GET", "/api/jobs/active", "", ck, "", map[string]string{"X-Idle": strconv.Itoa(int(e.Now().Sub(last).Seconds()))}).Code
		}
		if (code == 200) != c.alive {
			t.Errorf("%s: %d after %s", c.name, code, e.Now().Sub(start))
		}
		if !c.alive && e.Now().Sub(start) != store.DefaultIdle {
			t.Errorf("%s: ended after %s, should be %s", c.name, e.Now().Sub(start), store.DefaultIdle)
		}
	}
	// A second tab that was left open must not end a session that is still in use in the first tab.
	two := testenv.NewEnv(t)
	tabs, _, _ := two.Login(two.Code(0))
	for m := 1; m <= 60; m++ {
		two.Advance(time.Minute)
		for _, idle := range []int{0, m * 60} {
			if w := two.Do("GET", "/api/jobs/active", "", tabs, "", map[string]string{"X-Idle": strconv.Itoa(idle)}); w.Code != 200 {
				t.Fatalf("minute %d, tab idle for %d seconds: %d", m, idle, w.Code)
			}
		}
	}
	// Without the header (curl, an old UI) or with a value that makes no sense: treated as normal use.
	e := testenv.NewEnv(t)
	ck, _, _ := e.Login(e.Code(0))
	for _, h := range []string{"", "x", "-5"} {
		e.Advance(store.DefaultIdle - time.Minute)
		if w := e.Do("GET", "/api/jobs/active", "", ck, "", map[string]string{"X-Idle": h}); w.Code != 200 {
			t.Fatalf("X-Idle %q: %d", h, w.Code)
		}
	}
}

func TestAPITokenScopes(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	// creating a token requires the password again
	if code, _ := o.Post("/api/me/tokens", `{"name":"x","scope":"read"}`); code != 403 {
		t.Fatalf("creating a token without step-up should return 403, got %d", code)
	}
	o.Stepup()
	rd, _ := o.MkToken("read")
	op, _ := o.MkToken("operate")
	fu, fuID := o.MkToken("full")

	if c, _ := o.Bearer("GET", "/api/me", "", "mpt_salah-salah-salah-salah"); c != 401 {
		t.Fatalf("a fake token should return 401, got %d", c)
	}
	if c, _ := o.Bearer("GET", "/api/me", "", "bukan-token-sama-sekali-xxxx"); c != 401 {
		t.Fatalf("a wrong format should return 401, got %d", c)
	}
	// read-only
	if c, b := o.Bearer("GET", "/api/me", "", rd); c != 200 || !strings.Contains(b, `"via":"token"`) || !strings.Contains(b, `"scope":"read"`) {
		t.Fatalf("whoami token: %d %s", c, b)
	}
	if c, _ := o.Bearer("GET", "/api/sites", "", rd); c != 200 {
		t.Fatalf("GET with a read token should return 200, got %d", c)
	}
	if c, b := o.Bearer("POST", "/api/settings", `{"name":"Dilarang"}`, rd); c != 403 || !strings.Contains(b, "hanya-baca") {
		t.Fatalf("a read token must not write: %d %s", c, b)
	}
	// operate: may change settings, may not run step-up actions
	if c, b := o.Bearer("POST", "/api/settings", `{"name":"Lab Saya"}`, op); c != 200 {
		t.Fatalf("operate changing settings: %d %s", c, b)
	}
	if w := o.Do("GET", "/api/settings/public", "", "", "", nil); !strings.Contains(w.Body.String(), "Lab Saya") {
		t.Fatalf("the panel name did not change: %s", w.Body)
	}
	delBody := `{"db":"0","key":"app:cache"}`
	if c, b := o.Bearer("POST", "/api/redis/del", delBody, op); c != 403 || !strings.Contains(b, "full") {
		t.Fatalf("operate must not run step-up actions: %d %s", c, b)
	}
	if strings.Contains(o.Calls(), "[redis][del]") {
		t.Fatal("lab was called although the token is operate")
	}
	// full: step-up actions pass
	if c, b := o.Bearer("POST", "/api/redis/del", delBody, fu); c != 200 {
		t.Fatalf("a full token should pass: %d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "[redis][del]") {
		t.Fatalf("the full token did not call lab: %s", o.Calls())
	}
	// never through a token, not even full
	for _, p := range [][2]string{
		{"POST", "/api/auth/stepup"}, {"POST", "/api/me/password"}, {"GET", "/api/me/tokens"}, {"POST", "/api/me/tokens"},
		{"POST", "/api/me/2fa/disable"}, {"GET", "/api/me/devices"}, {"POST", "/api/db/mysql/proj/creds"}, {"GET", "/api/sites/demo/env"}, {"POST", "/api/sites/demo/env"},
	} {
		if c, b := o.Bearer(p[0], p[1], `{}`, fu); c != 403 || !strings.Contains(b, "tidak tersedia lewat token") {
			t.Fatalf("%s %s should return 403 for a full token: %d %s", p[0], p[1], c, b)
		}
	}
	// the route list does not contain the forbidden ones
	c, b := o.Bearer("GET", "/api/routes", "", rd)
	var rl struct{ Routes []struct{ Path string } }
	json.Unmarshal([]byte(b), &rl)
	if c != 200 || len(rl.Routes) < 50 {
		t.Fatalf("route list: %d %.200s", c, b)
	}
	for _, r := range rl.Routes {
		if strings.Contains(r.Path, "/creds") || strings.HasPrefix(r.Path, "/api/auth/") || strings.HasPrefix(r.Path, "/api/me/") || strings.HasSuffix(r.Path, "/env") {
			t.Fatalf("a forbidden route appears in the list: %s", r.Path)
		}
	}
	// audit trail
	found := false
	for _, r := range o.App.Store.RecentAudit(50) {
		if r.Action == "api_call" && strings.Contains(r.Detail, "POST /api/redis/del") {
			found = true
		}
	}
	if !found {
		t.Fatal("api_call was not recorded in the audit log")
	}
	// revoke -> rejected right away
	if c, _ := o.Post("/api/me/tokens/revoke", `{"id":`+testenv.ItoaTok(fuID)+`}`); c != 200 {
		t.Fatal("revoke failed")
	}
	if c, _ := o.Bearer("GET", "/api/me", "", fu); c != 401 {
		t.Fatalf("a revoked token should return 401, got %d", c)
	}
	// expired
	o.App.Now = func() time.Time { return o.Now().Add(91 * 24 * time.Hour) }
	if c, _ := o.Bearer("GET", "/api/me", "", rd); c != 401 {
		t.Fatalf("an expired token should return 401, got %d", c)
	}
}

func TestAPITokenLimitsAndValidation(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	for _, bad := range []string{`{"name":"","scope":"read"}`, `{"name":"<b>","scope":"read"}`, `{"name":"ok","scope":"root"}`, `{"name":"ok","scope":"read","days":400}`, `{"name":"ok","scope":"read","days":-1}`} {
		if c, _ := o.Post("/api/me/tokens", bad); c != 400 {
			t.Fatalf("%s should return 400, got %d", bad, c)
		}
	}
	for i := 0; i < store.MaxTokens; i++ {
		o.MkToken("read")
	}
	if c, _ := o.Post("/api/me/tokens", `{"name":"lebih","scope":"read"}`); c != 409 {
		t.Fatalf("over the limit should return 409, got %d", c)
	}
	// only the hash is stored
	var n int
	o.App.Store.DB.QueryRow("SELECT COUNT(*) FROM tokens WHERE hash LIKE 'mpt_%'").Scan(&n)
	if n != 0 {
		t.Fatal("the raw token is stored in the database")
	}
	// read-only account: the token is automatically read-only
	o.App.Store.SetRole("admin", "viewer")
	o.App.Store.DB.Exec("DELETE FROM tokens")
	tok, _, _ := o.App.Store.AddToken(1, "v", "full", 30, o.Now())
	if c, b := o.Bearer("POST", "/api/settings", `{"name":"X"}`, tok); c != 403 {
		t.Fatalf("a viewer must not write through a token: %d %s", c, b)
	}
	if c, b := o.Bearer("GET", "/api/me", "", tok); c != 200 || !strings.Contains(b, `"scope":"read"`) {
		t.Fatalf("a viewer's full token should drop to read: %d %s", c, b)
	}
}

func TestTwoFactorToggle(t *testing.T) {
	e := testenv.NewEnv(t)
	ck, cs, _ := e.Login(e.Code(0))
	e.Advance(time.Minute)
	if w := e.Do("GET", "/api/me/2fa", "", ck, "", nil); !strings.Contains(w.Body.String(), `"enabled":true`) {
		t.Fatalf("2FA should be on: %s", w.Body)
	}
	// wrong password / wrong code: rejected, 2FA stays on
	bad := `{"password":"salah-salah-salah","code":"` + e.Code(1) + `"}`
	if w := e.Do("POST", "/api/me/2fa/disable", bad, ck, cs, nil); w.Code != 400 {
		t.Fatalf("a wrong password should return 400: %d", w.Code)
	}
	if w := e.Do("POST", "/api/me/2fa/disable", `{"password":"kata-sandi-panjang-123","code":"000000"}`, ck, cs, nil); w.Code != 400 {
		t.Fatalf("a wrong code should return 400: %d", w.Code)
	}
	if e.App.Store.GetUser("admin").TOTPOn != true {
		t.Fatal("2FA is off although the request was rejected")
	}
	// the trusted device and the other sessions must be revoked
	_, _, tok := e.TrustLogin(true)
	if tok == "" {
		t.Fatal("setup: the trusted device was not created")
	}
	e.Advance(time.Minute)
	good := `{"password":"kata-sandi-panjang-123","code":"` + e.Code(0) + `"}`
	if w := e.Do("POST", "/api/me/2fa/disable", good, ck, cs, nil); w.Code != 200 {
		t.Fatalf("turning off 2FA: %d %s", w.Code, w.Body)
	}
	if w := e.Do("POST", "/api/me/2fa/disable", good, ck, cs, nil); w.Code != 409 {
		t.Fatalf("turning it off twice should return 409: %d", w.Code)
	}
	// sign-in: password only
	w := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil)
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"no2fa":true`) || testenv.CookieOf(w) == "" {
		t.Fatalf("sign-in without 2FA: %d %s", w.Code, w.Body)
	}
	if m := e.Do("GET", "/api/me", "", testenv.CookieOf(w), "", nil); m.Code != 200 {
		t.Fatalf("a session without 2FA should be a full session: %d", m.Code)
	}
	// the trusted devices have been revoked
	if n := len(e.App.Store.ListTrusted(1, "", e.Now())); n != 0 {
		t.Fatalf("there are still trusted devices: %d", n)
	}
	// turn it on again: needs step-up, and the code must be correct
	ck2, cs2 := testenv.CookieOf(w), testenv.CsrfOf(w)
	if w := e.Do("POST", "/api/me/2fa/setup", `{}`, ck2, cs2, nil); w.Code != 403 {
		t.Fatalf("setup without step-up should return 403: %d", w.Code)
	}
	e.Do("POST", "/api/auth/stepup", `{"password":"kata-sandi-panjang-123"}`, ck2, cs2, nil)
	sw := e.Do("POST", "/api/me/2fa/setup", `{}`, ck2, cs2, nil)
	var su struct{ Secret, URI string }
	json.Unmarshal(sw.Body.Bytes(), &su)
	secret, err := crypto.B32.DecodeString(su.Secret)
	if sw.Code != 200 || err != nil || len(secret) != 20 || !strings.HasPrefix(su.URI, "otpauth://") {
		t.Fatalf("setup 2FA: %d %s", sw.Code, sw.Body)
	}
	if w := e.Do("POST", "/api/me/2fa/enable", `{"code":"123456"}`, ck2, cs2, nil); w.Code != 400 {
		t.Fatalf("a wrong code should return 400: %d", w.Code)
	}
	if e.App.Store.GetUser("admin").TOTPOn {
		t.Fatal("2FA was turned on with a wrong code")
	}
	e.App.Store.AddTrusted(1, "laptop", e.Now())
	ew := e.Do("POST", "/api/me/2fa/enable", `{"code":"`+crypto.TotpAt(secret, e.Now().Unix()/30)+`"}`, ck2, cs2, nil)
	var en struct {
		Codes []string `json:"recovery_codes"`
	}
	json.Unmarshal(ew.Body.Bytes(), &en)
	if ew.Code != 200 || len(en.Codes) != 10 {
		t.Fatalf("enable 2FA: %d %s", ew.Code, ew.Body)
	}
	if n := len(e.App.Store.ListTrusted(1, "", e.Now())); n != 0 {
		t.Fatalf("enable should revoke the trusted devices: %d", n)
	}
	if w := e.Do("POST", "/api/me/2fa/setup", `{}`, ck2, cs2, nil); w.Code != 409 {
		t.Fatalf("setup while 2FA is on should return 409: %d", w.Code)
	}
	// sign-in asks for 2FA again, with the NEW key; the new recovery codes work
	if w := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil); !strings.Contains(w.Body.String(), "need_totp") {
		t.Fatalf("sign-in should ask for 2FA again: %s", w.Body)
	}
	lw := e.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil)
	tw := e.Do("POST", "/api/auth/totp", `{"code":"`+en.Codes[0]+`"}`, testenv.CookieOf(lw), testenv.CsrfOf(lw), nil)
	if tw.Code != 200 {
		t.Fatalf("a new recovery code was rejected: %d %s", tw.Code, tw.Body)
	}
}

func TestPanelSettings(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if w := o.Do("GET", "/api/settings/public", "", "", "", nil); w.Code != 200 || !strings.Contains(w.Body.String(), store.DefaultName) {
		t.Fatalf("the public settings should contain the default name without a sign-in: %d %s", w.Code, w.Body)
	}
	for _, bad := range []string{`{"name":""}`, `{"name":"<script>"}`, `{"name":"` + strings.Repeat("a", 41) + `"}`, `{"theme":"neon"}`, `{}`} {
		if c, _ := o.Post("/api/settings", bad); c != 400 {
			t.Fatalf("%s should return 400, got %d", bad, c)
		}
	}
	if c, b := o.Post("/api/settings", `{"name":"Dapur Lab 2","theme":"dark"}`); c != 200 || !strings.Contains(b, "Dapur Lab 2") || !strings.Contains(b, "dark") {
		t.Fatalf("save: %d %s", c, b)
	}
	if o.App.Store.Setting("panel_name", "") != "Dapur Lab 2" {
		t.Fatal("not saved")
	}
	// without a session: writing is rejected
	if w := o.Do("POST", "/api/settings", `{"name":"X"}`, "", "", nil); w.Code != 401 {
		t.Fatalf("without a session it should return 401: %d", w.Code)
	}
}

func TestPanelSettingsAdminOnlyDirect(t *testing.T) {
	e := testenv.NewEnv(t)
	r := httptest.NewRequest("POST", "/api/settings", strings.NewReader(`{"name":"Diretas"}`))
	w := httptest.NewRecorder()
	settings.PanelSettingsSet(e.App, w, r, &store.Session{User: "x", Role: "viewer", Stage: "full"})
	if w.Code != 403 || e.App.Store.Setting("panel_name", "") == "Diretas" {
		t.Fatalf("a non-admin should be rejected in the handler: %d", w.Code)
	}
}

func TestAccountManagement(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.DbFake)
	if c, _ := o.Post("/api/accounts", `{"name":"budi","role":"viewer"}`); c != 403 {
		t.Fatalf("creating an account without step-up should return 403: %d", c)
	}
	o.Stepup()
	for _, bad := range []string{`{"name":"B","role":"viewer"}`, `{"name":"ab","role":"viewer"}`, `{"name":"budi","role":"root"}`, `{"name":"bu di","role":"viewer"}`} {
		if c, _ := o.Post("/api/accounts", bad); c != 400 {
			t.Fatalf("%s should return 400: %d", bad, c)
		}
	}
	c, b := o.Post("/api/accounts", `{"name":"budi","role":"admin"}`)
	var mk struct {
		Temp string `json:"temp_password"`
	}
	json.Unmarshal([]byte(b), &mk)
	if c != 200 || len(mk.Temp) < 16 {
		t.Fatalf("create account: %d %s", c, b)
	}
	if c, _ := o.Post("/api/accounts", `{"name":"budi","role":"viewer"}`); c != 409 {
		t.Fatalf("a duplicate name should return 409: %d", c)
	}
	if strings.Contains(strings.Join(func() []string {
		var s []string
		for _, r := range o.App.Store.RecentAudit(50) {
			s = append(s, r.Detail)
		}
		return s
	}(), "|"), mk.Temp) {
		t.Fatal("the temporary password leaked into the audit log")
	}
	// first sign-in: 2FA is off, but the account is locked until the password is changed
	bc, bs, code := o.Login2("budi", mk.Temp)
	if code != 200 || bc == "" {
		t.Fatalf("sign-in of the new account: %d", code)
	}
	if c, b := o.As(bc, bs, "GET", "/api/me", ""); c != 200 || !strings.Contains(b, `"must_change":true`) {
		t.Fatalf("me should report must_change: %d %s", c, b)
	}
	for _, p := range []string{"/api/sites", "/api/db", "/api/accounts", "/api/system"} {
		if c, b := o.As(bc, bs, "GET", p, ""); c != 403 || !strings.Contains(b, "ganti kata sandi sementara") {
			t.Fatalf("%s should be locked before the password change: %d %s", p, c, b)
		}
	}
	o.As(bc, bs, "POST", "/api/auth/stepup", `{"password":"`+mk.Temp+`"}`)
	if c, b := o.As(bc, bs, "POST", "/api/me/password", `{"current":"`+mk.Temp+`","new":"sandi-baru-budi-12345"}`); c != 200 {
		t.Fatalf("changing the temporary password: %d %s", c, b)
	}
	if c, _ := o.As(bc, bs, "GET", "/api/sites", ""); c != 200 {
		t.Fatalf("should be unlocked after the password change: %d", c)
	}
	if _, _, code := o.Login2("budi", mk.Temp); code == 200 && o.App.Store.GetUser("budi").MustChange {
		t.Fatal("the temporary password still works")
	}

	// guard: your own account
	o.Stepup()
	for _, p := range []string{"role", "disable", "enable", "reset", "2fa-off", "remove"} {
		if c, _ := o.Post("/api/accounts/admin/"+p, `{"role":"viewer","confirm":"admin"}`); c != 400 {
			t.Fatalf("%s on your own account should return 400: %d", p, c)
		}
	}
	if c, _ := o.Post("/api/accounts/tidakada/disable", `{}`); c != 404 {
		t.Fatalf("an account that does not exist should return 404: %d", c)
	}
	// disable: budi's session ends, sign-in is rejected, then enable again
	if c, b := o.Post("/api/accounts/budi/disable", `{}`); c != 200 {
		t.Fatalf("disable: %d %s", c, b)
	}
	if c, _ := o.As(bc, bs, "GET", "/api/me", ""); c != 401 {
		t.Fatalf("the session of a disabled account should be dead: %d", c)
	}
	if _, _, code := o.Login2("budi", "sandi-baru-budi-12345"); code == 200 {
		t.Fatal("a disabled account can sign in")
	}
	o.Post("/api/accounts/budi/enable", `{}`)
	// change the role to viewer: tokens are revoked
	o.App.Store.AddToken(o.App.Store.GetUser("budi").ID, "t", "full", 30, o.Now())
	if c, _ := o.Post("/api/accounts/budi/role", `{"role":"viewer"}`); c != 200 {
		t.Fatal("role change failed")
	}
	var n int
	o.App.Store.DB.QueryRow("SELECT COUNT(*) FROM tokens WHERE user_id=?", o.App.Store.GetUser("budi").ID).Scan(&n)
	if n != 0 {
		t.Fatal("the tokens were not revoked when the role changed")
	}
	// reset: the old password stops working, must_change is set
	c, b = o.Post("/api/accounts/budi/reset", `{}`)
	json.Unmarshal([]byte(b), &mk)
	if c != 200 || len(mk.Temp) < 16 || !o.App.Store.GetUser("budi").MustChange {
		t.Fatalf("reset: %d %s", c, b)
	}
	if _, _, code := o.Login2("budi", "sandi-baru-budi-12345"); code == 200 {
		t.Fatal("the old password still works after the reset")
	}
	// reset with a password chosen by the admin: it is not sent back, a short one is rejected
	if c, _ := o.Post("/api/accounts/budi/reset", `{"password":"pendek"}`); c != 400 {
		t.Fatalf("a short password should return 400: %d", c)
	}
	c, b = o.Post("/api/accounts/budi/reset", `{"password":"pilihan-admin-123"}`)
	if c != 200 || strings.Contains(b, "pilihan-admin-123") || strings.Contains(b, "temp_password") || !o.App.Store.GetUser("budi").MustChange {
		t.Fatalf("reset with a chosen password: %d %s", c, b)
	}
	if _, _, code := o.Login2("budi", "pilihan-admin-123"); code != 200 {
		t.Fatalf("the chosen password does not work: %d", code)
	}
	// 2FA off for someone else
	if c, _ := o.Post("/api/accounts/budi/2fa-off", `{}`); c != 409 {
		t.Fatalf("budi's 2FA is already off: %d", c)
	}
	// remove: the name must be typed
	if c, _ := o.Post("/api/accounts/budi/remove", `{"confirm":"salah"}`); c != 400 {
		t.Fatalf("a wrong confirmation should return 400: %d", c)
	}
	if c, _ := o.Post("/api/accounts/budi/remove", `{"confirm":"budi"}`); c != 200 || o.App.Store.GetUser("budi") != nil {
		t.Fatal("remove failed")
	}
	// the last admin cannot be pushed out by another admin: two admins, one demotes the other and then the other way around
	o.Post("/api/accounts", `{"name":"citra","role":"admin"}`)
	if c, _ := o.Post("/api/accounts/citra/role", `{"role":"viewer"}`); c != 200 {
		t.Fatal("demoting the second admin should be allowed (another admin remains)")
	}
	if o.App.Store.AdminsExcept("citra") < 1 {
		t.Fatal("no admin is left")
	}
}

func TestAccountsNotForViewerOrToken(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.DbFake)
	o.Stepup()
	tok, _ := o.MkToken("full")
	for _, p := range [][2]string{{"GET", "/api/accounts"}, {"POST", "/api/accounts"}, {"POST", "/api/accounts/x/remove"}, {"POST", "/api/dbroot/mysql/passwd"}} {
		if c, b := o.Bearer(p[0], p[1], `{}`, tok); c != 403 || !strings.Contains(b, "tidak tersedia lewat token") {
			t.Fatalf("%s %s should return 403 for a full token: %d %s", p[0], p[1], c, b)
		}
	}
	o.App.Store.SetRole("admin", "viewer")
	vc, vs, _ := o.Login(o.Code(1))
	if c, _ := o.As(vc, vs, "GET", "/api/accounts", ""); c != 403 {
		t.Fatalf("a viewer must not see the accounts: %d", c)
	}
}

func TestDBUsersAndRoot(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.DbFake)
	pw := "SandiPilihanSendiri-9876"
	base := "/api/db/mariadb/proj/dbusers"
	if c, _ := o.Post(base, `{"user":"pembaca","privs":"ro"}`); c != 403 {
		t.Fatalf("without step-up it should return 403: %d", c)
	}
	o.Stepup()
	for _, bad := range []string{`{"user":"AB","privs":"ro"}`, `{"user":"pembaca","privs":"root"}`, `{"user":"pembaca","privs":"ro","password":"pendek"}`, `{"user":"x'; drop","privs":"ro"}`, `{"user":"pembaca","privs":"ro","password":"a'b'c'd'e'f'g'h'i'j"}`} {
		if c, _ := o.Post(base, bad); c != 400 {
			t.Fatalf("%s should return 400: %d", bad, c)
		}
	}
	if strings.Contains(o.Calls(), "[user][add]") {
		t.Fatal("lab was called with invalid input")
	}
	// random: lab returns the password once; it does not end up in the audit log or the job
	c, b := o.Post(base, `{"user":"pembaca","privs":"ro"}`)
	if c != 200 || !strings.Contains(b, "PwAcakDariLab") {
		t.Fatalf("add user with a random password: %d %s", c, b)
	}
	if strings.Contains(o.Calls(), "--password-stdin") {
		t.Fatal("stdin should not be used without a chosen password")
	}
	// own choice: through stdin, never in the arguments
	if c, b := o.Post(base, `{"user":"penulis","privs":"rw","password":"`+pw+`"}`); c != 200 {
		t.Fatalf("add user with a chosen password: %d %s", c, b)
	}
	last := o.Calls()[strings.LastIndex(o.Calls(), "CALL:"):]
	if !strings.Contains(last, "[--password-stdin]") || !strings.Contains(last, "STDIN=["+pw+"]") {
		t.Fatalf("the password should go through stdin: %s", last)
	}
	if strings.Count(last, pw) != 1 {
		t.Fatalf("the password appears in the arguments: %s", last)
	}
	for _, r := range o.App.Store.RecentAudit(50) {
		if strings.Contains(r.Detail, pw) || strings.Contains(r.Detail, "PwAcak") {
			t.Fatalf("the password leaked into the audit log: %s", r.Detail)
		}
	}
	if c, _ := o.Post(base+"/penulis/privs", `{"privs":"all"}`); c != 200 || !strings.Contains(o.Calls(), "[privs][proj][penulis]") {
		t.Fatal("changing the privileges failed")
	}
	if c, _ := o.Post(base+"/penulis/privs", `{"privs":"super"}`); c != 400 {
		t.Fatal("invalid privileges should return 400")
	}
	if c, _ := o.Post(base+"/penulis/passwd", `{"password":"x"}`); c != 400 {
		t.Fatal("a short password should return 400")
	}
	if c, _ := o.Post(base+"/penulis/remove", `{"confirm":"salah"}`); c != 400 {
		t.Fatal("remove without confirmation should return 400")
	}
	if c, _ := o.Post(base+"/penulis/remove", `{"confirm":"penulis"}`); c != 200 || !strings.Contains(o.Calls(), "[user][remove][proj][penulis]") {
		t.Fatal("removing the user failed")
	}
	// token: may read, may not write
	tok, _ := o.MkToken("full")
	if c, _ := o.Bearer("GET", base, "", tok); c != 200 {
		t.Fatalf("a token should be able to read the list: %d", c)
	}
	if c, b := o.Bearer("POST", base, `{"user":"agen","privs":"all"}`, tok); c != 403 || !strings.Contains(b, "tidak tersedia lewat token") {
		t.Fatalf("a token must not create a DB user: %d %s", c, b)
	}
	// root
	if c, _ := o.Post("/api/dbroot/mysql/passwd", `{"confirm":"mariadb"}`); c != 400 {
		t.Fatal("the root confirmation should be the engine name")
	}
	if c, _ := o.Post("/api/dbroot/redis/passwd", `{"confirm":"redis"}`); c != 400 {
		t.Fatal("an unknown engine should return 400")
	}
	if c, _ := o.Post("/api/dbroot/mysql/passwd", `{"confirm":"mysql","password":"pendek"}`); c != 400 {
		t.Fatal("a short root password should return 400")
	}
	if c, b := o.Post("/api/dbroot/mysql/passwd", `{"confirm":"mysql","password":"`+pw+`"}`); c != 200 {
		t.Fatalf("root passwd: %d %s", c, b)
	}
	last = o.Calls()[strings.LastIndex(o.Calls(), "CALL:"):]
	if !strings.Contains(last, "[root-passwd]") || strings.Count(last, pw) != 1 {
		t.Fatalf("root: the password should be in stdin only: %s", last)
	}
	// a project password of your own choice
	if c, _ := o.Post("/api/db/mariadb/proj/passwd", `{"confirm":"proj","password":"`+pw+`"}`); c != 200 || !strings.Contains(o.Calls(), "STDIN=["+pw+"]") {
		t.Fatal("setting a chosen project password failed")
	}
}

func TestAccountActionsNeedStepUpAndRevoke(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.DbFake)
	o.Stepup()
	_, b := o.Post("/api/accounts", `{"name":"budi","role":"admin"}`)
	var mk struct {
		Temp string `json:"temp_password"`
	}
	json.Unmarshal([]byte(b), &mk)
	o.App.Store.SetTempPassword(o.App.Store.GetUser("budi").ID, crypto.HashPassword("sandi-budi-12345678"))
	o.App.Store.DB.Exec("UPDATE users SET must_change=0 WHERE name='budi'")
	bc, bs, code := o.Login2("budi", "sandi-budi-12345678")
	if code != 200 {
		t.Fatalf("login budi: %d", code)
	}
	budi := o.App.Store.GetUser("budi")
	o.App.Store.AddToken(budi.ID, "t", "full", 30, o.Now())
	o.App.Store.AddTrusted(budi.ID, "hp", o.Now())
	// step-up expired: every sensitive action must return 403
	o.App.Store.DB.Exec("UPDATE sessions SET stepup=0")
	for _, p := range [][2]string{
		{"/api/accounts", `{"name":"dewi","role":"viewer"}`}, {"/api/accounts/budi/role", `{"role":"viewer"}`}, {"/api/accounts/budi/disable", `{}`},
		{"/api/accounts/budi/reset", `{}`}, {"/api/accounts/budi/remove", `{"confirm":"budi"}`}, {"/api/dbroot/mysql/passwd", `{"confirm":"mysql"}`},
		{"/api/db/mariadb/proj/dbusers", `{"user":"abc","privs":"ro"}`},
	} {
		if c, b := o.Post(p[0], p[1]); c != 403 || !strings.Contains(b, "kata sandi ulang") {
			t.Fatalf("%s without step-up should return 403: %d %s", p[0], c, b)
		}
	}
	if o.App.Store.GetUser("budi") == nil || o.App.Store.GetUser("budi").MustChange {
		t.Fatal("an action without step-up must not change anything")
	}
	o.Stepup()
	if c, _ := o.Post("/api/accounts/budi/role", `{"role":"viewer"}`); c != 200 {
		t.Fatal("role change failed")
	}
	role := ""
	for _, r := range o.App.Store.AccountRows("admin") {
		if r.Name == "budi" {
			role = r.Role
		}
	}
	if role != "viewer" {
		t.Fatalf("the role was not saved: %q", role)
	}
	if c, _ := o.As(bc, bs, "GET", "/api/me", ""); c != 401 {
		t.Fatalf("budi's session should be revoked when the role changes: %d", c)
	}
	// a reset revokes sessions, trusted devices and tokens
	bc, bs, _ = o.Login2("budi", "sandi-budi-12345678")
	o.App.Store.AddToken(budi.ID, "t2", "full", 30, o.Now())
	o.App.Store.AddTrusted(budi.ID, "hp2", o.Now())
	if c, _ := o.Post("/api/accounts/budi/reset", `{}`); c != 200 {
		t.Fatal("reset failed")
	}
	if c, _ := o.As(bc, bs, "GET", "/api/me", ""); c != 401 {
		t.Fatalf("the session should be revoked on reset: %d", c)
	}
	var nt, ntr int
	o.App.Store.DB.QueryRow("SELECT COUNT(*) FROM tokens WHERE user_id=?", budi.ID).Scan(&nt)
	o.App.Store.DB.QueryRow("SELECT COUNT(*) FROM trusted WHERE user_id=?", budi.ID).Scan(&ntr)
	if nt != 0 || ntr != 0 {
		t.Fatalf("tokens (%d) or trusted devices (%d) were not revoked on reset", nt, ntr)
	}
}

func TestAsyncJobLifecycleAndStaleMarking(t *testing.T) {
	o := testenv.NewP3Env(t)
	c, b := o.Post("/api/php/8.4/install", `{}`)
	if c != 202 {
		t.Fatalf("should return 202: %d %s", c, b)
	}
	id := testenv.JobID(t, b)
	j := o.WaitJob(id)
	if j.Status != "ok" || !strings.Contains(o.Calls(), "CALL:[php][install][8.4]") {
		t.Fatalf("job: %+v calls=%s", j, o.Calls())
	}
	g := o.Do("GET", "/api/jobs/"+testenv.Itoa(id), "", o.Cookie, "", nil)
	if g.Code != 200 || !strings.Contains(g.Body.String(), `"status":"ok"`) {
		t.Fatalf("GET job: %d %s", g.Code, g.Body)
	}
	if w := o.Do("GET", "/api/jobs/99999", "", o.Cookie, "", nil); w.Code != 404 {
		t.Fatalf("job that does not exist: %d", w.Code)
	}
	for _, p := range []string{"abc", "-1", "0", "1;2"} {
		if w := o.Do("GET", "/api/jobs/"+p, "", o.Cookie, "", nil); w.Code != 400 {
			t.Errorf("/api/jobs/%s -> %d", p, w.Code)
		}
	}
	o.App.Store.AddJob("x", "yatim", "berjalan", "", 0, o.Now())
	o.App.Store.MarkStaleJobs(o.Now())
	var st string
	o.App.Store.DB.QueryRow("SELECT status FROM jobs WHERE action='yatim'").Scan(&st)
	if st != "terputus" {
		t.Fatalf("an orphaned job should be 'terputus': %s", st)
	}
}

func TestRuntimeEndpoints(t *testing.T) {
	o := testenv.NewP3Env(t)
	bad := []string{"/api/runtime/ruby/3/install", "/api/runtime/node/22;rm/install", "/api/runtime/node/--help/use", "/api/runtime/node/..%2Fx/install", "/api/runtime/node/latest;x/remove", "/api/runtime/-rf/1/use"}
	o.Stepup() // so that the rejection really comes from validation, not from step-up or the request body
	for _, p := range bad {
		body := `{}`
		if strings.HasSuffix(p, "/remove") {
			parts := strings.Split(p, "/")
			body = `{"confirm":"` + parts[3] + "@" + parts[4] + `"}`
		}
		if c, b := o.Post(p, body); c != 400 {
			t.Errorf("%s -> %d %s (should be 400 from validation)", p, c, b)
		}
	}
	if o.Calls() != "" {
		t.Fatalf("lab terpanggil: %s", o.Calls())
	}
	c, b := o.Post("/api/runtime/node/24/install", `{}`)
	if c != 202 {
		t.Fatalf("%d", c)
	}
	o.WaitJob(testenv.JobID(t, b))
	if c, _ := o.Post("/api/runtime/node/24/use", `{}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[runtime][use][node][24]") {
		t.Fatalf("use: %d %s", c, o.Calls())
	}
	o.Advance(store.StepupTTL + time.Second) // the step-up from the validation part has expired
	if c, _ := o.Post("/api/runtime/node/22.23.5/remove", `{"confirm":"node@22.23.5"}`); c != 403 {
		t.Fatalf("remove without step-up: %d", c)
	}
	o.Stepup()
	if c, _ := o.Post("/api/runtime/node/22.23.5/remove", `{"confirm":"node"}`); c != 400 {
		t.Fatalf("confirmation: %d", c)
	}
	if c, _ := o.Post("/api/runtime/node/22.23.5/remove", `{"confirm":"node@22.23.5"}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[runtime][remove][node][22.23.5]") {
		t.Fatalf("remove: %d", c)
	}
	l := o.Do("GET", "/api/runtime", "", o.Cookie, "", nil).Body.String()
	if !strings.Contains(l, `"tool":"node","version":"26.13.1","default":true`) {
		t.Fatalf("list: %s", l)
	}
}

func TestUpdatesCheckAndApply(t *testing.T) {
	o := testenv.NewP3Env(t)
	l := o.Do("GET", "/api/updates", "", o.Cookie, "", nil).Body.String()
	for _, s := range []string{`"name":"mycli"`, `"major":true`, `"source":"mise"`, `"pins":["mysql@8.4","postgresql@17"]`, `"kind":"app"`, `"kind":"lib"`, `"kind":"runtime"`, `"kind":"service"`, `"errors":[]`, `"target":"npm:9router"`} {
		if !strings.Contains(l, s) {
			t.Errorf("update without %s: %s", s, l)
		}
	}
	body := func(target, confirm string, pinned bool) string {
		p := "false"
		if pinned {
			p = "true"
		}
		return `{"target":"` + target + `","confirm":"` + confirm + `","allow_pinned":` + p + `}`
	}
	if c, _ := o.Post("/api/updates/apply", body("mycli", "mycli", false)); c != 403 {
		t.Fatalf("without step-up: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	for _, b := range []string{body("mycli", "lain", false), body("x;y", "x;y", false), body("-rf", "-rf", false), body("mise:ruby", "mise:ruby", false), body("../x", "../x", false), body("", "", false)} {
		if c, _ := o.Post("/api/updates/apply", b); c != 400 {
			t.Errorf("should return 400: %s -> %d", b, c)
		}
	}
	for _, b := range []string{body("newver:php:8.1", "newver:php:8.1", false), body("newver:php:8", "newver:php:8", false), body("newver:php:8.5;id", "newver:php:8.5;id", false), body("newver:php:../x", "newver:php:../x", false), body("newver:mise:ruby@3", "newver:mise:ruby@3", false), body("newver:mise:node@", "newver:mise:node@", false), body("newver:mise:node@26;id", "newver:mise:node@26;id", false), body("newver:mise:../x@1", "newver:mise:../x@1", false), body("newver:", "newver:", false), body("newver:other:x", "newver:other:x", false), body("newver:mise:node", "newver:mise:node", false), body("npm:../x", "npm:../x", false), body("npm:", "npm:", false), body("npm:A", "npm:A", false), body("npm:x;id", "npm:x;id", false), body("lib:all", "lib", false), body("lib:other", "lib:other", false), body("npm:"+strings.Repeat("a", 61), "npm:"+strings.Repeat("a", 61), false)} {
		if c, _ := o.Post("/api/updates/apply", b); c != 400 {
			t.Errorf("should return 400: %s -> %d", b, c)
		}
	}
	if o.Calls() != before {
		t.Fatal("lab was called with bad input")
	}
	c, b := o.Post("/api/updates/apply", body("postgresql@17", "postgresql@17", true))
	if c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[update][apply][postgresql@17][--allow-pinned]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	o.Advance(store.StepupTTL + time.Second)
	o.Stepup()
	_, b = o.Post("/api/updates/apply", body("mise:pnpm", "mise:pnpm", false))
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[update][apply][mise:pnpm] STDIN") || strings.Contains(strings.Split(o.Calls(), "mise:pnpm")[1], "--allow-pinned") {
		t.Fatalf("mise argv: %s", o.Calls())
	}
	for _, tg := range []string{"npm:9router", "lib:all", "newver:php:8.7", "newver:php:8.6", "newver:mise:python@3.15", "newver:mise:node@28"} {
		o.Advance(store.StepupTTL + time.Second)
		o.Stepup()
		c, b := o.Post("/api/updates/apply", body(tg, tg, false))
		if c != 202 {
			t.Fatalf("%s: %d %s", tg, c, b)
		}
		o.WaitJob(testenv.JobID(t, b))
		if !strings.Contains(o.Calls(), "CALL:[update][apply]["+tg+"]") || strings.Contains(strings.Split(o.Calls(), "["+tg+"]")[1], "--allow-pinned") {
			t.Fatalf("%s argv: %s", tg, o.Calls())
		}
	}
}

func TestExtActionGuards(t *testing.T) {
	o := testenv.NewDevEnv(t)
	before := o.Calls()
	if c, _ := o.Post("/api/php/8.4/ext/redis/install", `{}`); c != 403 {
		t.Fatalf("without step-up it should return 403: %d", c)
	}
	o.Stepup()
	for _, p := range []string{"/api/php/8.4/ext/swoole/install", "/api/php/8.4/ext/redis/exec", "/api/php/8.4/ext/re;id/install", "/api/php/8.4/ext/-f/install", "/api/php/8.100/ext/redis/install", "/api/php/7.4/ext/redis/install", "/api/php/8.5;id/ext/redis/install", "/api/php/8.4/ext/REDIS/install"} {
		if c, _ := o.Post(p, `{}`); c != 400 && c != 404 {
			t.Errorf("%s -> %d", p, c)
		}
	}
	if c, _ := o.Post("/api/php/8.4/ext/redis/install", `{"x":1}`); c != 400 {
		t.Errorf("an unknown field should return 400: %d", c)
	}
	if o.Calls() != before {
		t.Fatalf("lab was called with bad input: %s", o.Calls())
	}
	for _, act := range []string{"install", "remove", "enable", "disable"} {
		c, b := o.Post("/api/php/8.4/ext/redis/"+act, `{}`)
		if c != 202 {
			t.Fatalf("%s: %d %s", act, c, b)
		}
		o.WaitJob(testenv.JobID(t, b))
		if !strings.Contains(o.Calls(), "CALL:[ext]["+act+"][8.4][redis]") {
			t.Errorf("argv %s: %s", act, o.Calls())
		}
	}
	o.Advance(store.StepupTTL + time.Second)
	if c, _ := o.Post("/api/php/8.4/ext/redis/remove", `{}`); c != 403 {
		t.Fatalf("an expired step-up should return 403: %d", c)
	}
}

func TestSetRoleRevokesSessions(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if o.App.Store.SetRole("tidak-ada", "viewer") {
		t.Error("a user that does not exist should return false")
	}
	name := o.App.Store.UserRows()[0].Name
	for _, bad := range []string{"root", "", "ADMIN", "admin;x"} {
		if o.App.Store.SetRole(name, bad) {
			t.Errorf("role %q should be rejected", bad)
		}
	}
	if w := o.Do("GET", "/api/me", "", o.Cookie, "", nil); w.Code != 200 {
		t.Fatalf("the session should still be alive: %d", w.Code)
	}
	if !o.App.Store.SetRole(name, "viewer") {
		t.Fatal("SetRole failed")
	}
	if w := o.Do("GET", "/api/me", "", o.Cookie, "", nil); w.Code != 401 {
		t.Errorf("the session should be revoked after a role change: %d", w.Code)
	}
}

func TestDestructiveNeedsConfirmAndStepUp(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if c, _ := o.Post("/api/sites/demo/remove", `{"confirm":"demo"}`); c != 403 {
		t.Fatalf("without step-up it should return 403: %d", c)
	}
	if c, _ := o.Post("/api/db/mysql/proj/drop", `{"confirm":"proj"}`); c != 403 {
		t.Fatalf("drop without step-up should return 403: %d", c)
	}
	o.Stepup()
	if c, _ := o.Post("/api/db/mysql/proj/drop", `{"confirm":"salah"}`); c != 400 {
		t.Fatalf("a wrong confirmation should return 400: %d", c)
	}
	if o.Calls() != "" {
		t.Fatal("lab was called before the conditions were met")
	}
	if c, b := o.Post("/api/db/mysql/proj/drop", `{"confirm":"proj"}`); c != 200 {
		t.Fatalf("drop sah: %d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[db][drop][proj][--engine][mysql] STDIN=[proj]") {
		t.Fatalf("wrong argv/stdin for drop: %s", o.Calls())
	}
	// step-up expired
	o.Advance(store.StepupTTL + time.Second)
	if c, _ := o.Post("/api/sites/demo/remove", `{"confirm":"demo"}`); c != 403 {
		t.Fatalf("an expired step-up should return 403: %d", c)
	}
}

func TestSessionIdleAndAbsoluteExpiry(t *testing.T) {
	e := testenv.NewEnv(t)
	c, _, _ := e.Login(e.Code(0))
	e.Advance(store.DefaultIdle - time.Minute)
	if w := e.Do("GET", "/api/me", "", c, "", nil); w.Code != 200 {
		t.Fatal("an active session was rejected")
	}
	e.Advance(store.DefaultIdle + time.Second)
	if w := e.Do("GET", "/api/me", "", c, "", nil); w.Code != 401 {
		t.Fatal("an idle session did not expire")
	}
	c2, _, _ := e.Login(e.Code(0))
	for i := 0; i < 30; i++ { // still active every 25 minutes, but past the absolute limit of 12 hours
		e.Advance(25 * time.Minute)
		e.Do("GET", "/api/me", "", c2, "", nil)
	}
	if w := e.Do("GET", "/api/me", "", c2, "", nil); w.Code != 401 {
		t.Fatal("the absolute limit of 12 hours is not enforced")
	}
}

func TestPwdStageExpires(t *testing.T) {
	e := testenv.NewEnv(t)
	w1 := e.Do("POST", "/api/auth/login", `{"name":"admin","password":"kata-sandi-panjang-123"}`, "", "", nil)
	e.Advance(store.PwdTTL + time.Second)
	if w := e.Do("POST", "/api/auth/totp", `{"code":"`+e.Code(0)+`"}`, testenv.CookieOf(w1), testenv.CsrfOf(w1), nil); w.Code != 401 {
		t.Fatalf("the password stage should expire: %d", w.Code)
	}
}

func TestStepUp(t *testing.T) {
	e := testenv.NewEnv(t)
	c, cs, _ := e.Login(e.Code(0))
	ss := e.App.Session(httptest.NewRequest("GET", "/", nil))
	_ = ss
	if m := e.Do("GET", "/api/me", "", c, "", nil); !strings.Contains(m.Body.String(), `"stepup":false`) {
		t.Fatal("stepup should be false at the start")
	}
	if w := e.Do("POST", "/api/auth/stepup", `{"password":"kata-sandi-panjang-123"}`, c, cs, nil); w.Code != 200 {
		t.Fatalf("stepup: %d %s", w.Code, w.Body)
	}
	if m := e.Do("GET", "/api/me", "", c, "", nil); !strings.Contains(m.Body.String(), `"stepup":true`) {
		t.Fatal("stepup was not recorded")
	}
	e.Advance(store.StepupTTL + time.Second)
	if m := e.Do("GET", "/api/me", "", c, "", nil); !strings.Contains(m.Body.String(), `"stepup":false`) {
		t.Fatal("stepup did not expire")
	}
}

func TestAuditChainDetectsTamper(t *testing.T) {
	e := testenv.NewEnv(t)
	e.Login("000000")
	e.Login(e.Code(0))
	n, err := e.App.Store.VerifyAudit()
	if err != nil || n < 3 {
		t.Fatalf("the chain should be intact: n=%d err=%v", n, err)
	}
	db, _ := sql.Open("sqlite", "file:"+e.Dbp)
	db.Exec("UPDATE audit SET action='nothing' WHERE id=2")
	db.Close()
	e.App.Store.DB.Close()
	st2, _ := store.OpenStore(e.Dbp)
	if _, err := st2.VerifyAudit(); err == nil {
		t.Fatal("a changed audit row was not detected")
	}
}

// Atomic guard: of two simultaneous requests with the same code, only one may win.
func TestUseTOTPStepIsAtomic(t *testing.T) {
	e := testenv.NewEnv(t)
	u := e.App.Store.GetUser("admin")
	if !e.App.Store.UseTOTPStep(u.ID, 100) {
		t.Fatal("the first step should be accepted")
	}
	if e.App.Store.UseTOTPStep(u.ID, 100) || e.App.Store.UseTOTPStep(u.ID, 99) {
		t.Fatal("the same step or an older one should be rejected")
	}
	if !e.App.Store.UseTOTPStep(u.ID, 101) {
		t.Fatal("a newer step should be accepted")
	}
}

func TestRealSiteLifecycle(t *testing.T) {
	if os.Getenv("PANEL_REAL") != "3" {
		t.Skip("set PANEL_REAL=3")
	}
	o := testenv.NewOpsEnv(t, "x")
	home, _ := os.UserHomeDir()
	a := o.App
	a.LabBin, a.Home, a.SitesDir = "/opt/homebrew/bin/macpanel", home, home+"/MacPanel/server/nginx/sites"
	a.NginxDir, a.CertDir, a.LogDir, a.ErrLog = home+"/MacPanel/server/nginx", "/opt/homebrew/etc/nginx/certs", "/opt/homebrew/var/log/nginx/sites", "/opt/homebrew/var/log/nginx/error.log"
	a.Timeout = 90 * time.Second
	dir := home + "/MacPanel/wwwroot/.paneltest/public"
	os.MkdirAll(dir, 0o755)
	os.WriteFile(dir+"/index.html", []byte("PANELTEST-INDEX"), 0o644)
	os.WriteFile(dir+"/.env", []byte("RAHASIA"), 0o644)
	cleanup := func() {
		exec.Command("/opt/homebrew/bin/macpanel", "site", "remove", "paneltest").Run()
		os.RemoveAll(home + "/MacPanel/wwwroot/.paneltest")
		os.Remove(a.LogDir + "/paneltest.log")
	}
	cleanup2 := cleanup
	defer cleanup2()
	step := func(n string, ok bool, extra ...any) {
		t.Helper()
		if !ok {
			cf, _ := os.ReadFile(home + "/MacPanel/server/nginx/sites/paneltest.conf")
			el, _ := exec.Command("tail", "-n", "4", a.ErrLog).Output()
			t.Logf("CONFIG:\n%s\nERROR LOG:\n%s", cf, el)
			t.Fatalf("STEP FAILED: %s %v", n, extra)
		}
		t.Log("PASSED:", n)
	}
	lan, _ := exec.Command("ipconfig", "getifaddr", "en1").Output()
	lanIP := strings.TrimSpace(string(lan))

	c, b := o.Post("/api/sites", `{"name":"paneltest","target":"`+dir+`"}`)
	step("create a site through the panel -> lab -> addsite", c == 200, c, b)
	g := o.Do("GET", "/api/sites/paneltest/settings", "", o.Cookie, "", nil).Body.String()
	step("the settings read as legacy/static", strings.Contains(g, `"kind":"legacy"`) && strings.Contains(g, `"mode":"statis"`), g)

	c, b = o.Post("/api/sites/paneltest/settings", `{"mode":"statis","target":"`+dir+`","preset":"spa","max_body_mb":10,"read_timeout_s":60,"force_https":true,"gzip":true,"rewrites":[{"from":"^/old$","to":"/new","flag":"permanent"}]}`)
	step("save the settings (SPA + rewrite) -> nginx -t -> a REAL reload", c == 200, c, b)
	var code int
	var body string
	var waited time.Duration
	for start := time.Now(); ; {
		code, body, _ = testenv.RealGet(t, "127.0.0.1", "paneltest.lab", "/dalam/rute/spa")
		waited = time.Since(start)
		if code == 200 || waited > 5*time.Second {
			break
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Logf("new config active after %v (graceful reload)", waited)
	step("the SPA fallback works in the real nginx", code == 200 && strings.Contains(body, "PANELTEST-INDEX"), code, body)
	var loc string
	code, _, loc = testenv.RealGet(t, "127.0.0.1", "paneltest.lab", "/old")
	step("the permanent rewrite works (301 -> /new)", code == 301 && strings.HasSuffix(loc, "/new"), code, loc)
	code, body, _ = testenv.RealGet(t, "127.0.0.1", "paneltest.lab", "/.env")
	step("the dotfile /.env is blocked (404) and does not leak", code == 404 && !strings.Contains(body, "RAHASIA"), code)
	if lanIP != "" {
		code, _, _ = testenv.RealGet(t, lanIP, "paneltest.lab", "/")
		step("from the LAN IP still 403 (the template keeps tailnet_only)", code == 403, code)
	}

	o.Stepup()
	cur := o.SiteConf("paneltest")
	_ = cur
	path := home + "/MacPanel/server/nginx/sites/paneltest.conf"
	read := func() string { b, _ := os.ReadFile(path); return string(b) }
	before := read()
	bad := strings.Replace(before, "    client_max_body_size 10m;", "    client_max_body_size 5x;", 1)
	step("the broken edit is ready", bad != before)
	c, b = o.Post("/api/sites/paneltest/config", `{"sha":"`+crypto.Sha256hex(before)+`","content":`+testenv.JsonQuote(bad)+`}`)
	step("an edit that passes the policy but not nginx -t => 422 + rollback", c == 422 && strings.Contains(b, "config lama dipulihkan"), c, b)
	step("the config file is IDENTICAL byte for byte after the rollback", read() == before)
	code, body, _ = testenv.RealGet(t, "127.0.0.1", "paneltest.lab", "/x")
	step("the site still answers after the rollback (nginx is not broken)", code == 200 && strings.Contains(body, "PANELTEST-INDEX"), code)

	evil := strings.Replace(before, "    client_max_body_size 10m;", "    location /boc { allow all; }", 1)
	c, b = o.Post("/api/sites/paneltest/config", `{"sha":"`+crypto.Sha256hex(before)+`","content":`+testenv.JsonQuote(evil)+`}`)
	step("the policy refuses the edit 'allow all' (400), nginx is not touched", c == 400 && read() == before, c, b)

	good := strings.Replace(before, "    client_max_body_size 10m;", "    client_max_body_size 20m;\n    add_header X-Panel-Test ok always;", 1)
	c, b = o.Post("/api/sites/paneltest/config", `{"sha":"`+crypto.Sha256hex(before)+`","content":`+testenv.JsonQuote(good)+`}`)
	step("a valid edit of the config is applied (200)", c == 200 && read() == good, c, b)

	vs := a.Store.Versions("paneltest")
	var firstID int64
	for _, v := range vs {
		if cc, _ := a.Store.VersionContent("paneltest", v.ID); cc == before {
			firstID = v.ID
		}
	}
	step("the version from before the edit is saved", firstID != 0, vs)
	o.Advance(store.StepupTTL + time.Second)
	o.Stepup()
	c, b = o.Post("/api/sites/paneltest/restore", `{"id":`+testenv.Itoa(firstID)+`}`)
	step("restore the old version (step-up) => the file is back", c == 200 && read() == before, c, b)

	s := o.Do("GET", "/api/sites/paneltest/ssl", "", o.Cookie, "", nil).Body.String()
	step("real SSL information (mkcert, still valid)", strings.Contains(s, `"exists":true`) && strings.Contains(s, `"expired":false`), s)
	o.Advance(store.StepupTTL + time.Second)
	o.Stepup()
	c, b = o.Post("/api/sites/paneltest/ssl/renew", `{}`)
	step("renew the certificate (lab -> mkcert -> reload)", c == 200, c, b)
	code, _, _ = testenv.RealGet(t, "127.0.0.1", "paneltest.lab", "/")
	step("the site still answers 200 with the new certificate", code == 200, code)

	lg := o.Do("GET", "/api/sites/paneltest/logs?kind=access&n=50", "", o.Cookie, "", nil).Body.String()
	step("the access log of the site holds the request from before", strings.Contains(lg, "/dalam/rute/spa"), lg)

	o.Advance(store.StepupTTL + time.Second)
	o.Stepup()
	c, b = o.Post("/api/sites/paneltest/remove", `{"confirm":"paneltest"}`)
	step("remove the site through the panel (step-up + confirmation) => lab", c == 200, c, b)
	_, err := os.Stat(path)
	step("the config file is gone", err != nil)
	for start := time.Now(); time.Since(start) < 5*time.Second; time.Sleep(50 * time.Millisecond) {
		if code, _, _ = testenv.RealGet(t, "127.0.0.1", "paneltest.lab", "/"); code != 200 {
			break
		}
	}
	step("the site is no longer served (after a graceful reload)", code != 200, code)
}

func TestNginxTestFailureRollsBackByteIdentical(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	os.WriteFile(filepath.Join(o.Home, "sites", "toko.conf"), []byte(o.Base()), 0o644)
	orig := o.SiteConf("toko")
	o.Stepup()
	os.WriteFile(filepath.Join(o.Home, "fail_test"), nil, 0o644)
	edit := strings.Replace(orig, "try_files $uri =404;", "try_files $uri /index.html;", 1)
	c, b := o.RawEdit("toko", edit)
	if c != 422 || !strings.Contains(b, "config lama dipulihkan") {
		t.Fatalf("should return 422 + a rollback message: %d %s", c, b)
	}
	if o.SiteConf("toko") != orig {
		t.Fatal("ROLLBACK FAILED: the file is not identical to the previous one")
	}
	if strings.Contains(o.Calls(), "[reload]") {
		t.Fatal("reload must not be called after nginx -t failed")
	}
	if vs := o.App.Store.Versions("toko"); len(vs) != 1 || !strings.HasPrefix(vs[0].Note, "sebelum:") {
		t.Fatalf("only the version from before the change should exist: %+v", vs)
	}
}

func TestRestoreVersion(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	os.WriteFile(filepath.Join(o.Home, "sites", "toko.conf"), []byte(o.Base()), 0o644)
	orig := o.SiteConf("toko")
	o.Stepup()
	o.RawEdit("toko", strings.Replace(orig, "try_files $uri =404;", "try_files $uri /index.html;", 1))
	vs := o.App.Store.Versions("toko")
	var origID int64
	for _, v := range vs {
		if c, _ := o.App.Store.VersionContent("toko", v.ID); c == orig {
			origID = v.ID
		}
	}
	if origID == 0 {
		t.Fatalf("the original version was not saved: %+v", vs)
	}
	o.Advance(store.StepupTTL + time.Second) // step-up expired
	if c, _ := o.Post("/api/sites/toko/restore", `{"id":`+testenv.Itoa(origID)+`}`); c != 403 {
		t.Fatalf("restore without step-up should return 403: %d", c)
	}
	o.Stepup()
	if c, b := o.Post("/api/sites/toko/restore", `{"id":`+testenv.Itoa(origID)+`}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if o.SiteConf("toko") != orig {
		t.Fatal("the version was not restored")
	}
	if c, _ := o.Post("/api/sites/toko/restore", `{"id":99999}`); c != 404 {
		t.Fatalf("id that does not exist: %d", c)
	}
	// a version that now violates the policy must not be restored
	o.App.Store.DB.Exec("INSERT INTO conf_versions(site,at,usr,sha,note,content) VALUES('toko',1,'x','h','n',?)", "server { allow all; }")
	var badID int64
	o.App.Store.DB.QueryRow("SELECT MAX(id) FROM conf_versions").Scan(&badID)
	if c, _ := o.Post("/api/sites/toko/restore", `{"id":`+testenv.Itoa(badID)+`}`); c != 400 {
		t.Fatalf("a dangerous version should be rejected: %d", c)
	}
}

// Since 1.6 `error_page` has to be in front of the access list. A version from before that has it behind, and could not be restored anymore.
func TestRestoreAVersionWithItsOwnErrorPageFromBefore16(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	if err := os.WriteFile(filepath.Join(o.Home, "sites", "toko.conf"), []byte(o.Base()), 0o600); err != nil {
		t.Fatal(err)
	}
	o.Stepup()
	guard := "include " + o.App.NginxDir + "/snippets/tailnet_only.conf;"
	restore := func(conf string) (int, string) {
		t.Helper()
		o.App.Store.AddVersion("toko", "admin", conf, "lama", o.Now())
		return o.Post("/api/sites/toko/restore", `{"id":`+testenv.Itoa(o.App.Store.Versions("toko")[0].ID)+`}`)
	}
	server := func(mid string) string {
		return "server {\n    listen 443 ssl;\n    server_name toko.lab;\n    " + guard + "\n    ssl_certificate " + o.App.CertDir + "/toko.lab.pem;\n    ssl_certificate_key " + o.App.CertDir + "/toko.lab-key.pem;\n" + mid +
			"    location / {\n        error_page 405 /a.html;\n        proxy_pass http://127.0.0.1:3000;\n    }\n}\n"
	}
	code, b := restore("# mine\n" + server("    error_page 404 /404.html;  # own\n    gzip on;\n    error_page 500 502 /5xx.html;\n") + server(""))
	want := strings.Replace("# mine\n"+server("    gzip on;\n")+server(""), "    "+guard, "    error_page 404 /404.html;  # own\n    error_page 500 502 /5xx.html;\n    "+guard, 1)
	if got := o.SiteConf("toko"); code != 200 || got != want {
		t.Fatalf("%d %s\n%s", code, b, got)
	}
	if code, b = restore(server("    gzip on; error_page 404 /404.html;\n")); code != 400 || !strings.Contains(b, "tailnet_only.conf") {
		t.Fatalf("what is not a line of its own is left alone, and refused: %d %s", code, b)
	}
}

func TestVersionsPrunedTo20AndDeduped(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	for i := 0; i < 30; i++ {
		o.App.Store.AddVersion("toko", "u", "isi-"+testenv.Itoa(int64(i)), "n", o.Now())
	}
	o.App.Store.AddVersion("toko", "u", "isi-29", "n", o.Now()) // consecutive duplicate
	if n := len(o.App.Store.Versions("toko")); n != 20 {
		t.Fatalf("should be 20 versions: %d", n)
	}
}

func TestAccountCreateWithChosenPassword(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.Stepup()
	for _, bad := range []string{`{"name":"rina","password":"pendek"}`, `{"name":"rinarinarina","password":"rinarinarina"}`} {
		if c, _ := o.Post("/api/accounts", bad); c != 400 {
			t.Errorf("should return 400: %s -> %d", bad, c)
		}
	}
	c, b := o.Post("/api/accounts", `{"name":"rina","password":"sandi-pilihan-rina1"}`)
	if c != 200 || strings.Contains(b, "sandi-pilihan-rina1") || strings.Contains(b, "temp_password") {
		t.Fatalf("create: %d %s", c, b)
	}
	if u := o.App.Store.GetUser("rina"); u == nil || !u.MustChange {
		t.Fatal("the account should exist and be required to change its password")
	}
	c, b = o.Post("/api/accounts", `{"name":"andi"}`)
	if c != 200 || !strings.Contains(b, "temp_password") {
		t.Fatalf("without a password, one should be generated: %d %s", c, b)
	}
}

func TestMyProfile(t *testing.T) {
	o := testenv.NewP3Env(t)
	png := "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
	ok := []string{`{"display_name":"Alex Doe","avatar":"icon:rocket"}`, `{"display_name":"","avatar":""}`, `{"display_name":"R","avatar":"` + png + `"}`}
	for _, b := range ok {
		if c, r := o.Post("/api/me/profile", b); c != 200 {
			t.Errorf("should return 200: %.80s -> %d %s", b, c, r)
		}
	}
	bad := []string{
		`{"display_name":"<script>","avatar":""}`, `{"display_name":"a\nb","avatar":""}`, `{"display_name":"` + strings.Repeat("x", 41) + `","avatar":""}`,
		`{"display_name":"","avatar":"javascript:alert(1)"}`, `{"display_name":"","avatar":"https://evil/x.png"}`, `{"display_name":"","avatar":"data:image/svg+xml;base64,PHN2Zz4="}`,
		`{"display_name":"","avatar":"data:image/png;base64,AAAA\" onerror=\"x"}`, `{"display_name":"","avatar":"icon:../x"}`, `{"display_name":"","avatar":"data:image/png;base64,` + strings.Repeat("A", 60001) + `"}`, `{"display_name":"","avatar":"","x":1}`,
	}
	for _, b := range bad {
		if c, _ := o.Post("/api/me/profile", b); c != 400 && c != 413 {
			t.Errorf("should be rejected: %.90s -> %d", b, c)
		}
	}
	o.Post("/api/me/profile", `{"display_name":"Alex Doe","avatar":"icon:rocket"}`)
	c, b := o.As(o.Cookie, o.Csrf, "GET", "/api/me", "")
	if c != 200 || !strings.Contains(b, `"display_name":"Alex Doe"`) || !strings.Contains(b, `"avatar":"icon:rocket"`) {
		t.Fatalf("/api/me: %d %s", c, b)
	}
}

func TestMyLang(t *testing.T) {
	o := testenv.NewP3Env(t)
	for _, ok := range []string{`{"lang":"en"}`, `{"lang":"pt-br"}`, `{"lang":""}`} {
		if c, _ := o.Post("/api/me/lang", ok); c != 200 {
			t.Errorf("should return 200: %s -> %d", ok, c)
		}
	}
	for _, bad := range []string{`{"lang":"EN"}`, `{"lang":"en;drop"}`, `{"lang":"../x"}`, `{"lang":"abcdefgh"}`, `{"x":1}`} {
		if c, _ := o.Post("/api/me/lang", bad); c != 400 {
			t.Errorf("should return 400: %s -> %d", bad, c)
		}
	}
	o.Post("/api/me/lang", `{"lang":"en"}`)
	if _, b := o.As(o.Cookie, o.Csrf, "GET", "/api/me", ""); !strings.Contains(b, `"lang":"en"`) {
		t.Fatalf("/api/me: %s", b)
	}
}

func TestUpdatesPinGuards(t *testing.T) {
	o := testenv.NewP3Env(t)
	pin := func(name string, on bool) (int, string) {
		p := "false"
		if on {
			p = "true"
		}
		return o.Post("/api/updates/pin", `{"name":"`+name+`","pin":`+p+`}`)
	}
	if c, _ := pin("composer", true); c != 403 {
		t.Fatalf("without step-up it should return 403: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	for _, bad := range []string{"", "x;id", "../x", "-rf", "A", "$(id)", strings.Repeat("a", 61), "a b"} {
		if c, _ := pin(bad, true); c != 400 {
			t.Errorf("%q should return 400: %d", bad, c)
		}
	}
	if o.Calls() != before {
		t.Fatal("lab was called with a bad name")
	}
	c, b := pin("composer", true)
	if c != 202 {
		t.Fatalf("pin: %d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[update][pin][composer]") || strings.Contains(strings.Split(o.Calls(), "[pin][composer]")[1], "--off") {
		t.Fatalf("argv pin: %s", o.Calls())
	}
	o.Advance(store.StepupTTL + time.Second)
	o.Stepup()
	c, b = pin("composer", false)
	if c != 202 {
		t.Fatalf("unpin: %d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[update][pin][composer][--off]") {
		t.Fatalf("argv unpin: %s", o.Calls())
	}
}

func TestPHPVersionsAreOpenEndedButWellFormed(t *testing.T) {
	o := testenv.NewDevEnv(t)
	o.Stepup()
	// The panel accepts a new series in a valid format (8.7, 9.0); lab checks that it exists. There is no fixed list to change when a new PHP is released.
	for _, v := range []string{"8.6", "8.7", "8.10", "9.0"} {
		c, b := o.Post("/api/php/"+v+"/ext/redis/install", `{}`)
		if c != 202 {
			t.Fatalf("valid version %s should be accepted: %d %s", v, c, b)
		}
		o.WaitJob(testenv.JobID(t, b))
	}
	before := o.Calls()
	for _, v := range []string{"8.1", "8.0", "7.4", "8.100", "08.5", "8.5.1", "8.5;id", "x.y", "8"} {
		if c, _ := o.Post("/api/php/"+v+"/ext/redis/install", `{}`); c != 400 && c != 404 {
			t.Errorf("invalid version %q should be rejected: %d", v, c)
		}
	}
	if o.Calls() != before {
		t.Fatal("lab was called with an invalid version")
	}
}

func TestDBVersionListSanitizesLabOutput(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.DbFake)
	c, b := o.GetJSON("/api/db/pgsql/versions")
	if c != 200 {
		t.Fatalf("versions: %d %s", c, b)
	}
	for _, bad := range []string{"18;id", "postgresql@evil", "postgresql@18;id"} {
		if strings.Contains(b, bad) {
			t.Errorf("an invalid value from lab got through: %s", b)
		}
	}
	for _, want := range []string{`"version":"16"`, `"version":"17"`, `"version":"18"`, `"active":"17"`} {
		if !strings.Contains(b, want) {
			t.Errorf("missing %s: %s", want, b)
		}
	}
	for _, e := range []string{"oracle", "PGSQL", "pgsql;id", "mariadb%00"} {
		if c, _ := o.GetJSON("/api/db/" + e + "/versions"); c != 400 && c != 404 {
			t.Errorf("engine %q should be rejected: %d", e, c)
		}
	}
}

func TestDBUpgradeGuardsAndArgv(t *testing.T) {
	o := testenv.NewOpsEnv(t, testenv.DbFake)
	up := func(engine, body string) (int, string) { return o.Post("/api/db/"+engine+"/upgrade", body) }
	good := `{"version":"18","mode":"switch","confirm":"postgresql@18"}`
	if c, _ := up("pgsql", good); c != 403 {
		t.Fatalf("without step-up it should return 403: %d", c)
	}
	o.Stepup()
	before := o.Calls()
	for name, tc := range map[string][2]string{
		"engine":                         {"oracle", good},
		"empty version":                  {"pgsql", `{"mode":"switch","confirm":"postgresql@"}`},
		"version with an injection":      {"pgsql", `{"version":"18;id","mode":"switch","confirm":"postgresql@18;id"}`},
		"version with a path":            {"pgsql", `{"version":"../18","mode":"switch","confirm":"postgresql@../18"}`},
		"version with 3 parts":           {"mysql", `{"version":"9.7.1","mode":"switch","confirm":"mysql@9.7.1"}`},
		"mode":                           {"pgsql", `{"version":"18","mode":"hapus","confirm":"postgresql@18"}`},
		"empty mode":                     {"pgsql", `{"version":"18","confirm":"postgresql@18"}`},
		"no confirmation":                {"pgsql", `{"version":"18","mode":"switch"}`},
		"wrong confirmation":             {"pgsql", `{"version":"18","mode":"switch","confirm":"postgresql@17"}`},
		"confirmation of another engine": {"pgsql", `{"version":"18","mode":"switch","confirm":"mysql@18"}`},
		"unknown key":                    {"pgsql", `{"version":"18","mode":"switch","confirm":"postgresql@18","force":true}`},
	} {
		if c, b := up(tc[0], tc[1]); c != 400 && c != 404 {
			t.Errorf("%s should be rejected: %d %s", name, c, b)
		}
	}
	if o.Calls() != before {
		t.Fatal("lab was called by an invalid request")
	}
	c, b := up("pgsql", good)
	if c != 202 {
		t.Fatalf("switch: %d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	calls := o.Calls()
	if !strings.Contains(calls, "CALL:[db][upgrade][pgsql][18][--yes]") || strings.Contains(strings.Split(calls, "[upgrade][pgsql][18]")[1], "--rehearse-only") {
		t.Fatalf("argv switch: %s", calls)
	}
	o.Advance(store.StepupTTL + time.Second)
	o.Stepup()
	c, b = up("mariadb", `{"version":"12.3","mode":"rehearse","confirm":"mariadb@12.3"}`)
	if c != 202 {
		t.Fatalf("rehearse: %d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if !strings.Contains(o.Calls(), "CALL:[db][upgrade][mariadb][12.3][--yes][--rehearse-only]") {
		t.Fatalf("argv rehearse: %s", o.Calls())
	}
}

func TestDBVersionHelperMatchesLabNaming(t *testing.T) {
	for _, tc := range []struct{ e, v, want string }{{"pgsql", "18", "postgresql@18"}, {"mysql", "9.7", "mysql@9.7"}, {"mariadb", "10.11", "mariadb@10.11"}} {
		if got, ok := databases.DBVersion(tc.e, tc.v); !ok || got != tc.want {
			t.Errorf("%s %s = %q %v", tc.e, tc.v, got, ok)
		}
	}
	for _, tc := range [][2]string{{"oracle", "18"}, {"pgsql", ""}, {"pgsql", "18;id"}, {"pgsql", "100"}, {"mysql", "9.7.1"}, {"mysql", ".7"}, {"pgsql", "-1"}} {
		if _, ok := databases.DBVersion(tc[0], tc[1]); ok {
			t.Errorf("%v should be rejected", tc)
		}
	}
}

// Expired or idle sessions must not pile up forever just because their token is never used again.
func TestNewSessionPrunesAbandonedSessions(t *testing.T) {
	e := testenv.NewEnv(t)
	st := e.App.Store
	u := st.GetUser("admin")
	now := time.Unix(1_800_000_000, 0)
	put := func(id, stage string, lastSeen, expires time.Time) {
		_, err := st.DB.Exec("INSERT INTO sessions(id,user_id,stage,csrf,created,last_seen,expires) VALUES(?,?,?,?,?,?,?)", id, u.ID, stage, "c", lastSeen.Unix(), lastSeen.Unix(), expires.Unix())
		if err != nil {
			t.Fatal(err)
		}
	}
	_, _ = st.DB.Exec("DELETE FROM sessions")
	put("kedaluwarsa", "full", now.Add(-2*time.Hour), now.Add(-time.Minute))
	put("menganggur", "full", now.Add(-31*time.Minute), now.Add(time.Hour))
	put("aktif", "full", now.Add(-5*time.Minute), now.Add(time.Hour))
	put("pwd-baru", "pwd", now.Add(-2*time.Minute), now.Add(3*time.Minute))
	st.NewSession(u.ID, "full", now)
	have := map[string]bool{}
	rows, _ := st.DB.Query("SELECT id FROM sessions WHERE user_id=?", u.ID)
	for rows.Next() {
		var id string
		_ = rows.Scan(&id)
		have[id] = true
	}
	_ = rows.Close()
	if have["kedaluwarsa"] || have["menganggur"] {
		t.Fatalf("expired/idle sessions should be pruned: %v", have)
	}
	if !have["aktif"] || !have["pwd-baru"] || len(have) != 3 {
		t.Fatalf("sessions that are still valid must not be deleted along with them: %v", have)
	}
}

func TestUpdatesApplyAllowMajorScope(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.Stepup()
	before := o.Calls()
	for _, tg := range []string{"mise:pnpm", "lib:all", "newver:php:8.6", "newver:mise:node@28"} {
		b := `{"target":"` + tg + `","confirm":"` + tg + `","allow_major":true}`
		if c, _ := o.Post("/api/updates/apply", b); c != 400 {
			t.Errorf("allow_major for %s should return 400 -> %d", tg, c)
		}
	}
	if o.Calls() != before {
		t.Fatal("lab was called for an allow_major that is rejected")
	}
	// npm (data rollback) and a single formula may ask for allow_major; lab limits it further to CLI tools and to libraries that are skipped only because of a
	// major version (e.g. fzf 0.75 -> 0.76).
	for _, tg := range []string{"npm:9router", "ripgrep", "fzf"} {
		o.Advance(store.StepupTTL + time.Second)
		o.Stepup()
		c, b := o.Post("/api/updates/apply", `{"target":"`+tg+`","confirm":"`+tg+`","allow_major":true}`)
		if c != 202 {
			t.Fatalf("%s: %d %s", tg, c, b)
		}
		o.WaitJob(testenv.JobID(t, b))
		if !strings.Contains(o.Calls(), "CALL:[update][apply]["+tg+"][--allow-major]") {
			t.Fatalf("argv: %s", o.Calls())
		}
	}
}
