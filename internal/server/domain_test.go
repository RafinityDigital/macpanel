package server_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestDomainStatusAndCheckPassThrough(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	c, b := o.GetJSON("/api/domain")
	if c != 200 || !strings.Contains(b, `"recommended":["lab","test","internal","home.arpa"]`) || !strings.Contains(o.Calls(), "CALL:[domain][status]") {
		t.Fatalf("%d %s", c, b)
	}
	c, b = o.Post("/api/domain/check", `{"tld":"test"}`)
	if c != 200 || !strings.Contains(o.Calls(), "CALL:[domain][check][test]") || !strings.Contains(b, `"level":"ok"`) {
		t.Fatalf("%d %s %s", c, b, o.Calls())
	}
}

func TestDomainCheckAndSetRejectMalformedTLDBeforeReachingLab(t *testing.T) {
	resetSudoLimiter()
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	before := o.Calls()
	bad := []string{"", "Lab", "-x", "a b", "lab;id", "../x", "lab\n", "--password-stdin", "a.b.c.d", strings.Repeat("a", 41), "aaaaaaaaaaaaaaa.bbbbbbbbbbbbbbb.ccccccccccccccc", "1abc", "lab ", " lab", "x_y", "lab\u0000"}
	for _, ep := range []string{"check", "set"} {
		for _, tld := range bad {
			body, _ := json.Marshal(map[string]any{"tld": tld, "confirm": tld, "password": "Sandi-Rahasia-123"})
			if c, _ := o.Post("/api/domain/"+ep, string(body)); c != 400 {
				t.Errorf("%s %q should give 400, got %d", ep, tld, c)
			}
		}
	}
	if o.Calls() != before {
		t.Fatalf("invalid input reached lab: %s", o.Calls())
	}
}

func TestDomainSetNeedsStepUpPasswordAndTypedConfirmation(t *testing.T) {
	resetSudoLimiter()
	o := testenv.NewWarpEnv(t)
	before := o.Calls()
	if c, _ := o.Post("/api/domain/set", `{"tld":"test","confirm":"test","password":"Sandi-Rahasia-123"}`); c == 200 || o.Calls() != before {
		t.Fatalf("should be rejected without step-up: %d", c)
	}
	o.Stepup()
	for _, body := range []string{
		`{"tld":"test","password":"Sandi-Rahasia-123"}`,
		`{"tld":"test","confirm":"tes","password":"Sandi-Rahasia-123"}`,
		`{"tld":"test","confirm":"TEST","password":"Sandi-Rahasia-123"}`,
		`{"tld":"test","confirm":"test"}`,
		`{"tld":"test","confirm":"test","password":""}`,
		`{"tld":"test","confirm":"test","password":"a\nb"}`,
	} {
		if c, _ := o.Post("/api/domain/set", body); c != 400 {
			t.Errorf("should give 400: %.70s -> %d", body, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called by an invalid request: %s", o.Calls())
	}
}

func TestDomainSetPasswordOnlyViaStdinMaskedAndAcceptRiskForwarded(t *testing.T) {
	resetSudoLimiter()
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	c, b := o.Post("/api/domain/set", `{"tld":"test","confirm":"test","password":"Sandi-Rahasia-123"}`)
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[domain][set][test][--password-stdin] STDIN=[Sandi-Rahasia-123]") {
		t.Fatalf("wrong arguments: %s", o.Calls())
	}
	if strings.Contains(strings.SplitN(o.Calls(), " STDIN=", 2)[0], "Sandi-Rahasia-123") {
		t.Fatal("the password must not be in the process arguments")
	}
	if strings.Contains(b, "Sandi-Rahasia-123") || !strings.Contains(b, "[disembunyikan]") {
		t.Fatalf("the password should be masked in the response: %s", b)
	}
	if au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String(); !strings.Contains(au, "domain_set") || strings.Contains(au, "Sandi-Rahasia-123") {
		t.Fatalf("the audit should record domain_set without the password: %.300s", au)
	}
	if strings.Contains(o.Calls(), "--accept-risk") {
		t.Fatal("--accept-risk must not be sent unless asked for")
	}
	resetSudoLimiter()
	if c, b := o.Post("/api/domain/set", `{"tld":"mycompany","confirm":"mycompany","accept_risk":true,"password":"Sandi-Rahasia-123"}`); c != 200 || !strings.Contains(o.Calls(), "[domain][set][mycompany][--password-stdin][--accept-risk]") {
		t.Fatalf("%d %s %s", c, b, o.Calls())
	}
}

func TestDomainFinishAndRollbackSameGuards(t *testing.T) {
	for _, act := range []string{"finish", "rollback"} {
		resetSudoLimiter()
		o := testenv.NewWarpEnv(t)
		before := o.Calls()
		if c, _ := o.Post("/api/domain/"+act, `{"password":"Sandi-Rahasia-123"}`); c == 200 || o.Calls() != before {
			t.Fatalf("%s without step-up: %d", act, c)
		}
		o.Stepup()
		if c, _ := o.Post("/api/domain/"+act, `{"password":""}`); c != 400 {
			t.Fatalf("%s with an empty password should give 400: %d", act, c)
		}
		if c, b := o.Post("/api/domain/"+act, `{"password":"Sandi-Rahasia-123"}`); c != 200 || !strings.Contains(o.Calls(), "CALL:[domain]["+act+"][--password-stdin]") {
			t.Fatalf("%s: %d %s %s", act, c, b, o.Calls())
		}
		if au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String(); !strings.Contains(au, "domain_"+act) {
			t.Fatalf("the audit should record domain_%s: %.200s", act, au)
		}
	}
}

func TestDomainWrongPasswordIsSharedLockout(t *testing.T) {
	resetSudoLimiter()
	o := testenv.NewWarpEnv(t)
	o.Stepup()
	if c, _ := o.Post("/api/domain/set", `{"tld":"test","confirm":"test","password":"salah"}`); c != 403 {
		t.Fatalf("a wrong password should give 403: %d", c)
	}
	for i := 0; i < 6; i++ {
		o.Post("/api/domain/set", `{"tld":"test","confirm":"test","password":"salah"}`)
	}
	if c, _ := o.Post("/api/domain/finish", `{"password":"Sandi-Rahasia-123"}`); c != 429 {
		t.Fatalf("the limiter should be shared with the other sudo actions: %d", c)
	}
	resetSudoLimiter()
}

func TestReadTLDFallsBackAndValidates(t *testing.T) {
	root := t.TempDir()
	if core.ReadTLD(root) != "lab" {
		t.Fatal("should be lab without the file")
	}
	if err := os.MkdirAll(filepath.Join(root, "server"), 0o755); err != nil {
		t.Fatal(err)
	}
	w := func(name, v string) {
		if err := os.WriteFile(filepath.Join(root, "server", name), []byte(v), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	cases := map[string]string{"test\n": "test", "  Home.Arpa \n": "home.arpa", "": "lab", "a b": "lab", "../x": "lab", "lab\nevil": "lab", strings.Repeat("a", 41): "lab", "1x": "lab"}
	for in, want := range cases {
		w("tld", in)
		if got := core.ReadTLD(root); got != want {
			t.Errorf("%q -> %q, want %q", in, got, want)
		}
	}
	w("tld", "test")
	if got := core.ActiveTLDs(root); len(got) != 1 || got[0] != "test" {
		t.Fatalf("without tld-old: %v", got)
	}
	w("tld-old", "lab\n")
	if got := core.ActiveTLDs(root); len(got) != 2 || got[0] != "test" || got[1] != "lab" {
		t.Fatalf("during the migration: %v", got)
	}
	w("tld-old", "test")
	if got := core.ActiveTLDs(root); len(got) != 1 {
		t.Fatalf("an old one equal to the new one must not be listed twice: %v", got)
	}
	w("tld-old", "bad value")
	if got := core.ActiveTLDs(root); len(got) != 1 {
		t.Fatalf("an invalid tld-old should be ignored: %v", got)
	}
}
