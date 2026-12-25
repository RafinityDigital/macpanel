package server_test

import (
	"encoding/json"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestWebhookReceiverSecurity(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	old := deploy.HookWait
	deploy.HookWait = func(time.Duration) {}
	t.Cleanup(func() { deploy.HookWait = old })
	o.App.LongTimeout = 20 * time.Second
	sec := testenv.SetupHook(t, o)
	push := `{"ref":"refs/heads/main","after":"0123456789abcdef"}`
	good := testenv.Sign(sec, push)
	before := o.Calls()

	// refusals: lab is not called, the answer is always the same 404
	cases := []struct{ name, site, body, sig, ev, ip string }{
		{"tanpa tanda tangan", "demo", push, "", "push", "9.9.9.1"},
		{"tanda tangan salah", "demo", push, testenv.Sign("salah", push), "push", "9.9.9.2"},
		{"tanda tangan untuk body lain", "demo", push, testenv.Sign(sec, push+" "), "push", "9.9.9.3"},
		{"tanpa awalan sha256=", "demo", push, strings.TrimPrefix(good, "sha256="), "push", "9.9.9.4"},
		{"sha1", "demo", push, "sha1=" + strings.TrimPrefix(good, "sha256="), "push", "9.9.9.5"},
		{"situs tidak ada", "nope", push, good, "push", "9.9.9.6"},
		{"situs inti", "panel", push, good, "push", "9.9.9.7"},
		{"nama aneh", "a;b", push, good, "push", "9.9.9.8"},
	}
	for _, c := range cases {
		w := o.Hook(c.site, c.body, c.sig, c.ev, "x"+c.name, c.ip)
		if w.Code != 404 && !(c.site == "a;b" && w.Code == 404) {
			t.Errorf("%s -> %d %s", c.name, w.Code, w.Body.String())
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab was called by an invalid request: %s", o.Calls())
	}
	// GET, other paths and other methods do not exist
	for _, p := range [][2]string{{"GET", "/hook/demo"}, {"GET", "/"}, {"POST", "/api/me"}, {"GET", "/api/sites"}, {"POST", "/hook/"}} {
		r := httptest.NewRequest(p[0], p[1], nil)
		w := httptest.NewRecorder()
		deploy.HookHandler(o.App).ServeHTTP(w, r)
		if w.Code != 404 && w.Code != 405 {
			t.Errorf("%s %s -> %d (the public listener may only serve POST /hook/{site})", p[0], p[1], w.Code)
		}
	}
	if h := o.Hook("demo", push, good, "issues", "hdr", "1.1.1.1").Header().Get("Cache-Control"); h != "no-store" {
		t.Errorf("Cache-Control should be no-store: %q", h)
	}
	// ping
	if w := o.Hook("demo", "{}", testenv.Sign(sec, "{}"), "ping", "p1", "1.1.1.1"); w.Code != 200 || o.Calls() != before {
		t.Errorf("ping: %d", w.Code)
	}
	// other events and other branches are ignored
	if w := o.Hook("demo", push, good, "issues", "e1", "1.1.1.1"); w.Code != 202 || o.Calls() != before {
		t.Errorf("other event: %d", w.Code)
	}
	other := `{"ref":"refs/heads/feature","after":"abc"}`
	if w := o.Hook("demo", other, testenv.Sign(sec, other), "push", "e2", "1.1.1.1"); w.Code != 202 || !strings.Contains(w.Body.String(), "branch") || o.Calls() != before {
		t.Errorf("other branch: %d %s", w.Code, w.Body.String())
	}
	tag := `{"ref":"refs/tags/main","after":"abc"}`
	if w := o.Hook("demo", tag, testenv.Sign(sec, tag), "push", "e3", "1.1.1.1"); w.Code != 202 || o.Calls() != before {
		t.Errorf("tag with the same name as the branch: %d", w.Code)
	}
	del := `{"ref":"refs/heads/main","deleted":true}`
	if w := o.Hook("demo", del, testenv.Sign(sec, del), "push", "e4", "1.1.1.1"); w.Code != 202 || o.Calls() != before {
		t.Errorf("hapus branch: %d", w.Code)
	}
	if w := o.Hook("demo", "bukan json", testenv.Sign(sec, "bukan json"), "push", "e5", "1.1.1.1"); w.Code != 400 {
		t.Errorf("broken payload: %d", w.Code)
	}
	big := strings.Repeat("x", deploy.HookMaxBody+10)
	if w := o.Hook("demo", big, testenv.Sign(sec, big), "push", "e6", "1.1.1.1"); w.Code != 413 {
		t.Errorf("too large: %d", w.Code)
	}
	// valid: runs the deploy with the configured steps, not with steps from the payload
	w := o.Hook("demo", push, good, "push", "ok1", "1.1.1.1")
	if w.Code != 202 {
		t.Fatalf("sah: %d %s", w.Code, w.Body.String())
	}
	var j struct{ Job int64 }
	json.Unmarshal(w.Body.Bytes(), &j)
	o.WaitJob(j.Job)
	if !strings.Contains(o.Calls(), "CALL:[deploy][run][demo][git_pull,composer_install]") {
		t.Fatalf("argv: %s", o.Calls())
	}
	// replay: the delivery number is not part of the signature, so a new number or no number is still the same delivery
	for _, id := range []string{"ok1", "nomor-baru", ""} {
		if w := o.Hook("demo", push, good, "push", id, "1.1.1.1"); w.Code != 202 || !strings.Contains(w.Body.String(), "ganda") {
			t.Errorf("replay with the number %q: %d %s", id, w.Code, w.Body.String())
		}
	}
	push = `{"ref":"refs/heads/main","after":"2222222222222222222222222222222222222222"}`
	good = testenv.Sign(sec, push)
	if w := o.Hook("demo", push, good, "push", "ok2", "1.1.1.1"); w.Code != 202 || !strings.Contains(w.Body.String(), "cepat") {
		t.Errorf("debounce: %d %s", w.Code, w.Body.String())
	}
	o.App.BG.Wait() // the delayed push finishes first
	o.Advance(time.Minute)
	push = `{"ref":"refs/heads/main","after":"3333333333333333333333333333333333333333"}`
	good = testenv.Sign(sec, push)
	if w := o.Hook("demo", push, good, "push", "ok3", "1.1.1.1"); w.Code != 202 || !strings.Contains(w.Body.String(), `"job"`) {
		t.Errorf("should run after the gap: %d %s", w.Code, w.Body.String())
	}
	// the audit contains the webhook action, without the secret
	time.Sleep(300 * time.Millisecond)
	if au := o.Do("GET", "/api/audit", "", o.Cookie, "", nil).Body.String(); !strings.Contains(au, "webhook_deploy") || !strings.Contains(au, "hook_reject") || strings.Contains(au, sec) {
		t.Errorf("audit: %s", au)
	}
	// turned off: the same 404 even with a correct signature
	o.Stepup()
	o.Post("/api/sites/demo/hook", `{"enabled":false,"branch":"main","steps":["git_pull"]}`)
	o.Advance(time.Minute)
	if w := o.Hook("demo", push, good, "push", "ok4", "1.1.1.9"); w.Code != 404 {
		t.Errorf("nonaktif: %d", w.Code)
	}
	if c, _ := o.Post("/api/sites/demo/hook/remove", `{}`); c != 200 {
		t.Errorf("hapus: %d", c)
	}
	if w := o.Hook("demo", push, good, "push", "ok5", "1.1.1.9"); w.Code != 404 {
		t.Errorf("removed: %d", w.Code)
	}
}
