package server_test

import (
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const httpsPath = "/api/sites/demo/public/https"

func TestPublicHTTPSAsksForThePasswordOnlyToTurnItOff(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	if c, b := o.Post(httpsPath, `{"on":true}`); c != 200 || !strings.Contains(o.Calls(), "[public][https][demo][on]") {
		t.Errorf("on: %d %s", c, b)
	}
	if c, b := o.Post(httpsPath, `{"on":false}`); c != 403 || !strings.Contains(b, "err.core.password_reverification_required") || strings.Contains(o.Calls(), "[off]") {
		t.Errorf("off without the password: %d %s", c, b)
	}
	o.Stepup()
	if c, b := o.Post(httpsPath, `{"on":false}`); c != 200 || !strings.Contains(o.Calls(), "[public][https][demo][off]") {
		t.Errorf("off: %d %s", c, b)
	}
	_, b := o.GetJSON("/api/audit")
	for _, a := range []string{"public_https_on", "public_https_off"} {
		if !strings.Contains(b, `"action":"`+a+`"`) || !strings.Contains(b, `"detail":"demo -\u003e ok"`) {
			t.Errorf("%s is not in Activity: %s", a, b)
		}
	}
}

func TestPublicHTTPSRefusesBadInputBeforeLab(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	o.Stepup()
	before := o.Calls()
	for _, b := range []string{``, `{}`, `{"on":null}`, `{"on":"off"}`, `{"on":0}`, `{"off":true}`, `{"on":false,"ack":true}`, `[]`, `false`} {
		if c, body := o.Post(httpsPath, b); c != 400 {
			t.Errorf("%s: %d %s", b, c, body)
		}
	}
	for path, want := range map[string]int{"/api/sites/home/public/https": 400, "/api/sites/nope/public/https": 404, "/api/sites/Bad_Name/public/https": 400} {
		if c, _ := o.Post(path, `{"on":false}`); c != want {
			t.Errorf("%s: %d", path, c)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called although the input was rejected: %s", o.Calls()[len(before):])
	}
}

// The same people as the other public routes of a site: an admin, and a token with enough scope.
func TestPublicHTTPSIsForTheSamePeopleAsOpeningTheSite(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	st := o.App.Store
	st.CreateAccount("budi", "x", []byte("x"), store.RoleViewer, 1)
	if _, err := st.DB.Exec("UPDATE users SET must_change=0"); err != nil {
		t.Fatal(err)
	}
	uid := st.GetUser("budi").ID
	o.Stepup()
	read, _ := o.MkToken("read")
	full, _ := o.MkToken("full")
	before := o.Calls()
	for _, role := range []string{`{"role":"viewer"}`, `{"role":"` + manager + `","sites":["demo"]}`} {
		if c, b := o.Post("/api/accounts/budi/role", role); c != 200 {
			t.Fatalf("%s: %d %s", role, c, b)
		}
		tok, ss := st.NewSession(uid, "full", o.Now())
		st.SetStepUp(st.GetSession(tok, o.Now(), 0).ID, o.Now().Add(time.Hour))
		for _, path := range []string{httpsPath, "/api/sites/demo/public/on"} {
			if c, b := o.As(tok, ss.CSRF, "POST", path, `{"on":true}`); c != 403 {
				t.Errorf("%s %s: %d %s", role, path, c, b)
			}
		}
	}
	if c, _ := o.Bearer("POST", httpsPath, `{"on":true}`, read); c != 403 {
		t.Errorf("a token that may only read: %d", c)
	}
	if strings.Contains(strings.TrimPrefix(o.Calls(), before), "[https]") {
		t.Errorf("a refused request reached lab: %s", o.Calls())
	}
	if c, b := o.Bearer("POST", httpsPath, `{"on":false}`, full); c != 200 {
		t.Errorf("a full token: %d %s", c, b)
	}
}

func TestPublicGetTellsWhetherHTTPSIsForced(t *testing.T) {
	for list, want := range map[string]string{`["toko"]`: "true", `["demo"]`: "false", `[]`: "true", `null`: "true", `"demo"`: "true", `[7,"demo"]`: "", `["demo-2"]`: "true"} {
		o, _, home := newDomainEnv(t, domainReady)
		put(t, home, "public.json", `{"installed":true,"ttl_default":120,"ttl_min":5,"ttl_max":1440,"tunnels":[],"plain_http":`+list+`}`)
		c, b := o.GetJSON("/api/sites/demo/public")
		if c != 200 || !strings.Contains(b, `"tunnel":null`) || want != "" && !strings.Contains(b, `"https":`+want) {
			t.Errorf("%s: %d %s", list, c, b)
		}
	}
	o, _, home := newDomainEnv(t, domainReady)
	put(t, home, "public.json", `{"installed":true,"tunnels":[]}`)
	if _, b := o.GetJSON("/api/sites/demo/public"); !strings.Contains(b, `"https":true`) {
		t.Errorf("without a list every site is on: %s", b)
	}
}
