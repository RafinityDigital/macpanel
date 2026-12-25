package server_test

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/qr"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// The QR code on screen holds the same key as the text below it, and that key is not left behind anywhere else.
func TestSetupOf2FASendsAScannableCodeAndKeepsTheKeyOutOfTheRecords(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if err := o.App.Store.DisableTOTP(1, ""); err != nil {
		t.Fatal(err)
	}
	w := o.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil)
	o.Cookie, o.Csrf = testenv.CookieOf(w), testenv.CsrfOf(w)
	o.Stepup()
	w = o.Do("POST", "/api/me/2fa/setup", `{}`, o.Cookie, o.Csrf, nil)
	var su struct {
		Secret, URI string
		QR          []string
	}
	if err := json.Unmarshal(w.Body.Bytes(), &su); w.Code != 200 || err != nil || su.Secret == "" {
		t.Fatalf("setup: %d %v", w.Code, err)
	}
	want, ok := qr.Encode(su.URI)
	if !ok || len(su.QR) == 0 || strings.Join(su.QR, "\n") != strings.Join(want.Rows(), "\n") {
		t.Fatalf("the QR code is not the URI that was sent: %d rows, fits: %v", len(su.QR), ok)
	}
	if !strings.Contains(su.URI, "secret="+su.Secret+"&issuer=panel") {
		t.Fatal("the URI holds another key than the one shown")
	}
	if cc := w.Header().Get("Cache-Control"); cc != "no-store" {
		t.Errorf("Cache-Control %q: the browser may store an answer that holds the key", cc)
	}
	audit, _ := json.Marshal(o.App.Store.RecentAudit(50))
	if !strings.Contains(string(audit), "2fa_setup") || strings.Contains(string(audit), su.Secret) || strings.Contains(o.Calls(), su.Secret) {
		t.Error("the setup must be audited without its key, and the key must not be sent to lab")
	}
}

// The default Terminal window of macOS (80 x 24) must show the whole code at once, or it cannot be scanned.
func TestTheCodeFitsADefaultTerminalWindow(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	_ = o.App.Store.DisableTOTP(1, "")
	w := o.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil)
	o.Cookie, o.Csrf = testenv.CookieOf(w), testenv.CsrfOf(w)
	o.Stepup()
	var su struct{ URI string }
	_ = json.Unmarshal(o.Do("POST", "/api/me/2fa/setup", `{}`, o.Cookie, o.Csrf, nil).Body.Bytes(), &su)
	c, _ := qr.Encode(su.URI)
	if rows := strings.Count(c.Terminal(), "\n"); rows < 20 || rows > 23 {
		t.Fatalf("%d lines for the account name %q (%d bytes)", rows, "admin", len(su.URI))
	}
}
