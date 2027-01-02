package server_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Repeated words, not random characters: gitleaks reads the whole history.
var cfLogin = "https://dash.cloudflare.com/argotunnel?aud=&callback=https%3A%2F%2Flogin.cloudflareaccess.org%2F" + strings.Repeat("contoh", 4) + "%3D"

// The answer of lab, exactly as in the contract with the CLI.
const domainReady = `{"installed": true, "domain": "contoh.com", "state": "ready", "message": "", "nameservers": ["a.ns.cloudflare.com"],
 "login": {"url": "", "expires": 0},
 "tunnel": {"running": true, "connected": true},
 "hook": {"on": true, "host": "hook", "url": "https://hook.contoh.com/hook/"},
 "hosts": [{"site": "toko", "host": "toko", "url": "https://toko.contoh.com", "since": 1790000000, "ready": true}],
 "leftover": ["lama.contoh.com"]}`

var fakeDomain = `D=$(dirname "$0")
case "$1 $2 $3" in
"public domain status") cat "$D/domain.json";;
"public status --json") cat "$D/public.json";;
"public domain login") [ -f "$D/fail" ] && { echo "macpanel: gagal, buka ` + cfLogin + ` lagi" >&2; exit 1; }; echo "Buka tautan ini: ` + cfLogin + `";;
*) [ -f "$D/fail" ] && { echo "macpanel: contoh.com belum memakai nameserver Cloudflare" >&2; exit 1; }; echo "OK: $*";;
esac`

type domainEnv interface {
	Post(path, body string) (int, string)
	GetJSON(path string) (int, string)
	As(cookie, csrf, method, path, body string) (int, string)
	Bearer(method, path, body, tok string) (int, string)
	MkToken(scope string) (string, int64)
	Calls() string
	Stepup()
	Now() time.Time
}

func newDomainEnv(t *testing.T, status string) (domainEnv, *core.App, string) {
	t.Helper()
	o := testenv.NewOpsEnv(t, fakeDomain)
	put(t, o.Home, "domain.json", status)
	return o, o.App, o.Home
}

func put(t *testing.T, dir, name, text string) {
	t.Helper()
	if err := os.WriteFile(filepath.Join(dir, name), []byte(text), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestPublicDomainPassesOnWhatLabReports(t *testing.T) {
	o, _, _ := newDomainEnv(t, domainReady)
	code, body := o.GetJSON("/api/public/domain")
	var got, want map[string]any
	if json.Unmarshal([]byte(body), &got) != nil || json.Unmarshal([]byte(domainReady), &want) != nil || code != 200 {
		t.Fatalf("%d %s", code, body)
	}
	if fmt.Sprint(got) != fmt.Sprint(want) {
		t.Errorf("\n got %v\nwant %v", got, want)
	}
}

// One odd value is emptied; everything next to it is still shown.
func TestPublicDomainFiltersOddValues(t *testing.T) {
	for name, c := range map[string]struct {
		edit [2]string // text of the contract -> what lab says instead
		has  []string
		not  []string
	}{
		"domain with a path":      {[2]string{`"domain": "contoh.com"`, `"domain": "contoh.com/x"`}, []string{`"domain":""`, `"state":"broken"`}, []string{"contoh.com/x"}},
		"domain of another kind":  {[2]string{`"domain": "contoh.com"`, `"domain": 7`}, []string{`"domain":""`, `"site":"toko"`, `"installed":true`}, nil},
		"unknown state":           {[2]string{`"state": "ready"`, `"state": "<b>"`}, []string{`"state":"broken"`, `"domain":"contoh.com"`}, []string{"<b>", `\u003cb`}},
		"nameserver":              {[2]string{`"a.ns.cloudflare.com"`, `"A.NS.Cloudflare.com.", "x y", "$(id)"`}, []string{`"nameservers":["a.ns.cloudflare.com"]`}, []string{"$(id)", "x y"}},
		"nameservers not a list":  {[2]string{`["a.ns.cloudflare.com"]`, `"a"`}, []string{`"nameservers":[]`, `"state":"ready"`}, nil},
		"connected not known":     {[2]string{`"connected": true`, `"connected": "ya"`}, []string{`"connected":null`, `"running":true`}, nil},
		"connected null":          {[2]string{`"connected": true`, `"connected": null`}, []string{`"connected":null`}, nil},
		"hook at another address": {[2]string{`https://hook.contoh.com/hook/`, `https://hook.jahat.example/hook/`}, []string{`"host":"hook","url":""`}, []string{"jahat"}},
		"site at another address": {[2]string{`https://toko.contoh.com`, `https://toko.jahat.example`}, []string{`"site":"toko","host":"toko","url":""`}, []string{"jahat"}},
		"a script as address":     {[2]string{`https://toko.contoh.com`, `javascript:alert(1)`}, []string{`"site":"toko"`}, []string{"javascript"}},
		"site name":               {[2]string{`"site": "toko"`, `"site": "../x"`}, []string{`"hosts":[]`, `"state":"ready"`}, []string{"../x"}},
		"leftover":                {[2]string{`"lama.contoh.com"`, `"lama.contoh.com", "a b", "<i>"`}, []string{`"leftover":["lama.contoh.com"]`}, []string{"a b"}},
		"secret in the message":   {[2]string{`"message": ""`, `"message": "gagal token=RAHASIA123 di ` + cfLogin + `"`}, []string{`"message":"gagal token=`}, []string{"RAHASIA123", "argotunnel"}},
	} {
		o, _, _ := newDomainEnv(t, strings.Replace(domainReady, c.edit[0], c.edit[1], 1))
		code, body := o.GetJSON("/api/public/domain")
		if code != 200 {
			t.Errorf("%s: %d %s", name, code, body)
		}
		for _, x := range c.has {
			if !strings.Contains(body, x) {
				t.Errorf("%s: %s is missing in %s", name, x, body)
			}
		}
		for _, x := range c.not {
			if strings.Contains(body, x) {
				t.Errorf("%s: %s got through in %s", name, x, body)
			}
		}
	}
	for _, broken := range []string{"", "tidak ada", `{"domain": `} {
		o, _, _ := newDomainEnv(t, broken)
		if code, body := o.GetJSON("/api/public/domain"); code != 502 || !strings.Contains(body, "err.sites.could_not_read_public_domain") {
			t.Errorf("%q: %d %s", broken, code, body)
		}
	}
}

func waiting(link string) string {
	s := strings.Replace(domainReady, `"state": "ready"`, `"state": "login"`, 1)
	return strings.Replace(s, `"login": {"url": "", "expires": 0}`, `"login": {"url": "`+link+`", "expires": 1790000900}`, 1)
}

func loginURL(t *testing.T, body string) string {
	t.Helper()
	var d struct{ Login struct{ URL string } }
	if err := json.Unmarshal([]byte(body), &d); err != nil {
		t.Fatal(err)
	}
	return d.Login.URL
}

func TestOnlyTheLoginLinkOfCloudflareReachesTheBrowser(t *testing.T) {
	o, _, _ := newDomainEnv(t, waiting(cfLogin))
	if _, body := o.GetJSON("/api/public/domain"); loginURL(t, body) != cfLogin {
		t.Errorf("the real link has to arrive whole: %s", body)
	}
	for _, bad := range []string{
		"https://jahat.example/argotunnel?aud=", "https://dash.cloudflare.com.jahat.example/argotunnel?aud=", "https://dash.cloudflare.com@jahat.example/argotunnel?aud=",
		"http://dash.cloudflare.com/argotunnel?aud=", "https://dash.cloudflare.com/argotunnel", "https://dash.cloudflare.com/lain?argotunnel?", "https://dash.cloudflare.com:8443/argotunnel?aud=",
		"https://dash.cloudflare.com/argotunnel?aud=' onclick='x", "https://dash.cloudflare.com/argotunnel?aud=#x", "javascript:alert(1)//https://dash.cloudflare.com/argotunnel?a", " " + cfLogin, cfLogin + `\nx`,
	} {
		o, _, _ := newDomainEnv(t, waiting(bad))
		code, body := o.GetJSON("/api/public/domain")
		if got := loginURL(t, body); code != 200 || got != "" || !strings.Contains(body, `"state":"login"`) {
			t.Errorf("%s: %d, link %q", bad, code, got)
		}
	}
}

func TestPublicDomainActionsCallLab(t *testing.T) {
	o, app, _ := newDomainEnv(t, domainReady)
	o.Stepup()
	for _, c := range []struct{ path, body, call, action, detail string }{
		{"/api/public/domain", `{"domain":"contoh.com"}`, "[public][domain][set][contoh.com]", "public_domain_set", "contoh.com"},
		{"/api/public/domain/login", `{}`, "[public][domain][login]", "public_domain_login", ""},
		{"/api/public/domain/remove", `{"confirm":"contoh.com"}`, "[public][domain][remove][--yes]", "public_domain_remove", "contoh.com"},
		{"/api/public/hook", `{"on":true,"ack":true}`, "[public][hook][on]", "public_hook_on", ""},
		{"/api/public/hook", `{"on":false}`, "[public][hook][off]", "public_hook_off", ""},
		{"/api/sites/demo/public/fixed", `{"host":"toko-1","ack":true}`, "[public][fixed][demo][--host][toko-1]", "public_fixed", "demo host=toko-1"},
	} {
		if code, b := o.Post(c.path, c.body); code != 200 || !strings.Contains(o.Calls(), "CALL:"+c.call+" ") {
			t.Errorf("%s: %d %s", c.path, code, b)
		}
		if _, b := o.GetJSON("/api/audit"); !strings.Contains(b, `"action":"`+c.action+`"`) || !strings.Contains(b, `"detail":"`+c.detail+` -\u003e ok"`) {
			t.Errorf("%s is not in Activity as %s %q", c.path, c.action, c.detail)
		}
	}
	if app.Mu.TryLock() {
		app.Mu.Unlock()
	} else {
		t.Error("the job lock was not released")
	}
}

func TestPublicDomainRefusesBadInputBeforeLab(t *testing.T) {
	o, _, _ := newDomainEnv(t, domainReady)
	o.Stepup()
	before := o.Calls()
	long := strings.Repeat("a", 64)
	for _, b := range []string{`{}`, `{"domain":""}`, `{"domain":"contoh"}`, `{"domain":"Contoh.com"}`, `{"domain":"https://contoh.com"}`, `{"domain":"contoh.com/"}`, `{"domain":"contoh.com."}`, `{"domain":".contoh.com"}`,
		`{"domain":"a..com"}`, `{"domain":"-a.com"}`, `{"domain":"a-.com"}`, `{"domain":"203.0.113.7"}`, `{"domain":"--yes"}`, `{"domain":"a.com\n"}`, `{"domain":"a b.com"}`, `{"domain":"*.contoh.com"}`,
		`{"domain":"` + long + `.com"}`, `{"domain":"` + strings.Repeat("abcdefgh.", 30) + `com"}`, `{"domain":"contoh.com","x":1}`, `{"domain":7}`} {
		if c, body := o.Post("/api/public/domain", b); c != 400 {
			t.Errorf("%s: %d %s", b, c, body)
		}
	}
	for _, b := range []string{`{}`, `{"host":"","ack":true}`, `{"host":"toko"}`, `{"host":"toko","ack":false}`, `{"host":"a.b","ack":true}`, `{"host":"Toko","ack":true}`, `{"host":"-a","ack":true}`, `{"host":"a-","ack":true}`,
		`{"host":"*","ack":true}`, `{"host":"a_b","ack":true}`, `{"host":"@","ack":true}`, `{"host":"` + long + `","ack":true}`, `{"host":"a\n","ack":true}`, `{"host":"toko","ack":true,"domain":"x.com"}`} {
		if c, body := o.Post("/api/sites/demo/public/fixed", b); c != 400 {
			t.Errorf("%s: %d %s", b, c, body)
		}
	}
	for path, want := range map[string]int{"/api/sites/home/public/fixed": 400, "/api/sites/nope/public/fixed": 404} {
		if c, _ := o.Post(path, `{"host":"toko","ack":true}`); c != want {
			t.Errorf("%s: %d", path, c)
		}
	}
	if c, _ := o.Post("/api/public/hook", `{"on":true}`); c != 400 {
		t.Errorf("the webhook without the confirmation: %d", c)
	}
	if o.Calls() != before {
		t.Fatalf("lab was called although the input was rejected: %s", o.Calls()[len(before):])
	}
	for _, b := range []string{`{}`, `{"confirm":"lain.com"}`, `{"confirm":"CONTOH.com"}`} {
		if c, body := o.Post("/api/public/domain/remove", b); c != 400 || !strings.Contains(body, "err.sites.public_domain_retype") {
			t.Errorf("%s: %d %s", b, c, body)
		}
	}
	if strings.Contains(o.Calls(), "[remove]") {
		t.Error("the domain was removed with another name")
	}
}

// lab says "disconnect it" when its settings are damaged; then there is no name that could be typed.
func TestPublicDomainWithDamagedSettingsCanBeRemoved(t *testing.T) {
	for state, want := range map[string]int{"broken": 200, "none": 400} {
		o, _, _ := newDomainEnv(t, strings.NewReplacer(`"domain": "contoh.com"`, `"domain": ""`, `"state": "ready"`, `"state": "`+state+`"`).Replace(domainReady))
		if c, _ := o.Post("/api/public/domain/remove", `{"confirm":""}`); c != 403 {
			t.Errorf("%s: without the password: %d", state, c)
		}
		o.Stepup()
		if c, b := o.Post("/api/public/domain/remove", `{"confirm":"contoh.com"}`); c != 400 {
			t.Errorf("%s: a name that cannot be compared: %d %s", state, c, b)
		}
		if c, b := o.Post("/api/public/domain/remove", `{"confirm":""}`); c != want || strings.Contains(o.Calls(), "[remove][--yes]") != (want == 200) {
			t.Errorf("%s: %d %s", state, c, b)
		}
	}
}

func TestPublicDomainAsksForThePasswordExceptToClose(t *testing.T) {
	o, _, _ := newDomainEnv(t, domainReady)
	for path, body := range map[string]string{"/api/public/domain": `{"domain":"contoh.com"}`, "/api/public/domain/login": `{}`, "/api/public/domain/remove": `{"confirm":"contoh.com"}`,
		"/api/public/hook": `{"on":true,"ack":true}`, "/api/sites/demo/public/fixed": `{"host":"toko","ack":true}`} {
		if c, b := o.Post(path, body); c != 403 || !strings.Contains(b, "err.core.password_reverification_required") {
			t.Errorf("%s: %d %s", path, c, b)
		}
	}
	if o.Calls() != "" {
		t.Errorf("lab was called before the password: %s", o.Calls())
	}
	if c, b := o.Post("/api/public/hook", `{"on":false}`); c != 200 {
		t.Errorf("closing: %d %s", c, b)
	}
	if c, b := o.Post("/api/sites/demo/public/off", `{}`); c != 200 {
		t.Errorf("closing a site: %d %s", c, b)
	}
}

// The link, also when lab fails while it shows it, is never in the answer, the job, or the audit trail.
func TestTheLoginLinkIsNeverStored(t *testing.T) {
	o, _, home := newDomainEnv(t, waiting(cfLogin))
	o.Stepup()
	for _, fail := range []bool{false, true} {
		want := 200
		if fail {
			put(t, home, "fail", "")
			want = 422
		}
		code, body := o.Post("/api/public/domain/login", `{}`)
		var r struct{ Job int64 }
		if json.Unmarshal([]byte(body), &r) != nil || code != want {
			t.Fatalf("%d %s", code, body)
		}
		_, job := o.GetJSON(fmt.Sprint("/api/jobs/", r.Job))
		_, audit := o.GetJSON("/api/audit")
		for where, text := range map[string]string{"the answer": body, "the job": job, "Activity": audit} {
			if strings.Contains(text, "argotunnel") || strings.Contains(text, "cloudflareaccess") || strings.Contains(text, "contohcontoh") {
				t.Errorf("fail=%v: the login link is in %s: %s", fail, where, text)
			}
		}
	}
}

func TestPublicDomainIsForAdminsInTheBrowser(t *testing.T) {
	o, app, _ := newDomainEnv(t, waiting(cfLogin))
	o.Stepup()
	full, _ := o.MkToken("full")
	routes := []struct{ method, path, body string }{
		{"GET", "/api/public/domain", ""}, {"POST", "/api/public/domain", `{"domain":"contoh.com"}`}, {"POST", "/api/public/domain/login", `{}`}, {"POST", "/api/public/domain/remove", `{"confirm":"contoh.com"}`},
		{"POST", "/api/public/hook", `{"on":true,"ack":true}`}, {"POST", "/api/public/hook", `{"on":false}`}, {"POST", "/api/sites/demo/public/fixed", `{"host":"toko","ack":true}`},
	}
	for _, r := range routes {
		if c, b := o.Bearer(r.method, r.path, r.body, full); c != 403 || !strings.Contains(b, "tidak tersedia lewat token API") {
			t.Errorf("a full token, %s %s: %d %s", r.method, r.path, c, b)
		}
	}
	st := app.Store
	session := func(name, role string) (string, string) {
		st.CreateAccount(name, "x", []byte("x"), role, 1)
		if _, err := st.DB.Exec("UPDATE users SET must_change=0"); err != nil {
			t.Fatal(err)
		}
		tok, ss := st.NewSession(st.GetUser(name).ID, "full", o.Now())
		st.SetStepUp(st.GetSession(tok, o.Now(), 0).ID, o.Now().Add(time.Hour))
		return tok, ss.CSRF
	}
	cookie, csrf := session("lihat", store.RoleViewer)
	if c, b := o.As(cookie, csrf, "GET", "/api/public/domain", ""); c != 200 || loginURL(t, b) != "" || !strings.Contains(b, `"domain":"contoh.com"`) {
		t.Errorf("a read-only account sees the state without the link: %d %s", c, b)
	}
	before := o.Calls()
	for _, r := range routes[1:] {
		if c, b := o.As(cookie, csrf, r.method, r.path, r.body); c != 403 {
			t.Errorf("a read-only account, %s: %d %s", r.path, c, b)
		}
	}
	session("budi", store.RoleViewer)
	if code, b := o.Post("/api/accounts/budi/role", `{"role":"`+manager+`","sites":["demo"]}`); code != 200 {
		t.Fatal(b)
	}
	tok, ss := st.NewSession(st.GetUser("budi").ID, "full", o.Now())
	cookie, csrf = tok, ss.CSRF
	routes[0].path = "/api/sites/demo/public" // of a site of their own: the leftover records there can be names of other sites
	for _, r := range append(routes, struct{ method, path, body string }{"GET", "/api/public/domain", ""}) {
		if c, b := o.As(cookie, csrf, r.method, r.path, r.body); c != 403 {
			t.Errorf("an operator, %s %s: %d %s", r.method, r.path, c, b)
		}
	}
	if o.Calls() != before {
		t.Errorf("a refused request reached lab: %s", o.Calls()[len(before):])
	}
}

// The tools of `panelctl mcp` are a fixed list of routes in cli/panelmcp.py.
func TestMCPHasNoToolForPublicAddresses(t *testing.T) {
	src, err := os.ReadFile("../../cli/panelmcp.py")
	if err != nil {
		t.Fatal(err)
	}
	used := regexp.MustCompile(`"(?:GET|POST) (/api/[^"]+)"`).FindAllStringSubmatch(string(src), -1)
	if len(used) < 10 {
		t.Fatalf("only %d routes found; is the scanner broken?", len(used))
	}
	for _, m := range used {
		if strings.Contains(m[1], "public") || strings.HasSuffix(m[1], "/hook") {
			t.Errorf("an agent can reach %s", m[1])
		}
	}
	for _, rt := range server.Routes() {
		if strings.HasPrefix(rt.Path, "/api/public/") || strings.HasSuffix(rt.Path, "/public/fixed") {
			if scope, _ := core.TokenScope(rt.Method, rt.Path); scope != "" {
				t.Errorf("%s %s is offered to a token (%s)", rt.Method, rt.Path, scope)
			}
		}
	}
}

func TestSitePublicShowsTheKindOfAddress(t *testing.T) {
	o, app, home := newDomainEnv(t, domainReady)
	row := func(site, kind, host, url string) string {
		return fmt.Sprintf(`{"site":"%s","active":true,"url":"%s","started":1,"expires":0,"seconds_left":0,"forever":true,"adjustable":false,"kind":"%s","host":"%s"}`, site, url, kind, host)
	}
	show := func(rows, domain string) string {
		put(t, home, "public.json", `{"installed":true,"ttl_default":120,"ttl_min":5,"ttl_max":1440,"tunnels":[`+rows+`],"domain":`+domain+`}`)
		code, body := o.GetJSON("/api/sites/demo/public")
		if code != 200 {
			t.Fatalf("%d %s", code, body)
		}
		return body
	}
	for name, c := range map[string]struct{ row, want, not string }{
		"fixed":                 {row("demo", "fixed", "toko", "https://toko.contoh.com"), `"url":"https://toko.contoh.com"`, `"kind":"temp"`},
		"fixed, another domain": {row("demo", "fixed", "toko", "https://toko.jahat.example"), `"kind":"fixed","host":"toko"`, "jahat"},
		"fixed, another host":   {row("demo", "fixed", "toko", "https://lain.contoh.com"), `"url":""`, "lain.contoh"},
		"fixed, an odd host":    {row("demo", "fixed", "a.b", "https://a.b.contoh.com"), `"host":""`, "a.b"},
		"temporary":             {row("demo", "temp", "", "https://a-b.trycloudflare.com"), `"url":"https://a-b.trycloudflare.com"`, `"kind":"fixed"`},
		"an older lab":          {strings.Replace(row("demo", "x", "", "https://a-b.trycloudflare.com"), `"kind":"x",`, "", 1), `"kind":"temp"`, `"kind":"fixed"`},
		"temporary, the domain": {row("demo", "temp", "toko", "https://toko.contoh.com"), `"url":""`, "https://toko.contoh.com"},
	} {
		if body := show(c.row, domainReady); !strings.Contains(body, c.want) || strings.Contains(body, c.not) {
			t.Errorf("%s: %s", name, body)
		}
	}
	if b := show("", domainReady); !strings.Contains(b, `"domain":{"domain":"contoh.com","leftover":["lama.contoh.com"],"state":"ready"}`) || !strings.Contains(b, `"waf":""`) {
		t.Errorf("domain: %s", b)
	}
	if b := show("", waiting(cfLogin)); strings.Contains(b, "argotunnel") {
		t.Errorf("the login link belongs to the Settings page: %s", b)
	}
	if b := show("", `null`); !strings.Contains(b, `"state":"none"`) {
		t.Errorf("an older lab without a domain: %s", b)
	}
	if err := os.MkdirAll(filepath.Join(app.NginxDir, "guard"), 0o755); err != nil {
		t.Fatal(err)
	}
	for guard, want := range map[string]string{`{"sites":{"demo":{"mode":"block"}}}`: "block", `{"sites":{"demo":{"mode":"off"}}}`: "off", `{"sites":{"lain":{"mode":"block"}}}`: "log",
		`{"sites":{"lain":7,"demo":{"mode":"block"}},"pages":[]}`: "block", `{"sites":{"demo":{"mode":"<x>"}}}`: "log", `{`: ""} {
		put(t, filepath.Join(app.NginxDir, "guard"), "guard.json", guard)
		if b := show("", domainReady); !strings.Contains(b, `"waf":"`+want+`"`) {
			t.Errorf("%s: want %q in %s", guard, want, b)
		}
	}
}

func TestWebhookCardKnowsItsPublicAddress(t *testing.T) {
	for status, want := range map[string]string{domainReady: `"public":"https://hook.contoh.com/hook/demo"`, strings.Replace(domainReady, `"on": true`, `"on": false`, 1): `"public":""`,
		strings.Replace(domainReady, "https://hook.contoh.com", "https://jahat.example", 1): `"public":""`, "rusak": `"public":null`} {
		o, _, _ := newDomainEnv(t, status)
		if c, b := o.GetJSON("/api/sites/demo/hook"); c != 200 || !strings.Contains(b, want) || !strings.Contains(b, `"configured":false`) {
			t.Errorf("want %s: %d %s", want, c, b)
		}
	}
}

func openFixed(t *testing.T, a *core.App, name, url string, started int64) {
	t.Helper()
	if err := os.MkdirAll(filepath.Join(a.Home, ".config/macminiops/public"), 0o700); err != nil {
		t.Fatal(err)
	}
	writeState(t, a.Home, "public/"+name+".json", fmt.Sprintf(`{"kind":"fixed","host":"%s","port":8450,"started":%d,"expires":0,"url":"%s"}`, name, started, url))
}

func TestOpenForeverUnderstandsPermanentAddresses(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	openFixed(t, o.App, "toko", "https://toko.contoh.com", 5)
	for i, bad := range []string{"http://a.contoh.com", "https://contoh.com", "https://a.contoh.com/x", "https://a.contoh.com:8443", "https://u@a.contoh.com", "javascript:x"} {
		openFixed(t, o.App, fmt.Sprint("x", i), bad, 5)
	}
	openSite(t, o.App, "yy", "https://toko.contoh.com", 5, 0) // a temporary one is never on another domain
	writeState(t, o.Home, "public/zz.json", `{"kind":"fixed","host":"zz","started":5,"expires":0,"url":"https://zz.contoh.com","paused":true}`)
	got := ""
	for _, s := range sites.OpenForever(o.App) {
		got += fmt.Sprintf("%s %s fixed=%v paused=%v\n", s.Name, s.URL, s.Fixed, s.Paused)
	}
	want := "toko https://toko.contoh.com fixed=true paused=false\n"
	for i := range 6 {
		want += fmt.Sprintf("x%d  fixed=true paused=false\n", i)
	}
	if want += "yy  fixed=false paused=false\nzz https://zz.contoh.com fixed=true paused=true\n"; got != want {
		t.Errorf("\n%s\nwant\n%s", got, want)
	}
}

// A permanent address comes back as itself, so nothing is sent; and one that replaces a random address was opened by the owner just now.
func TestAPermanentAddressIsNoNews(t *testing.T) {
	n, _, _, _, env := setupNotify(t, "bad")
	app := testenv.AppOf(env)
	o := env.(interface {
		Now() time.Time
		Advance(time.Duration)
	})
	tick := func() { o.Advance(6 * time.Minute); overview.PublicTick(app, o.Now()) }
	openSite(t, app, "toko", "https://first-one.trycloudflare.com", 100, 0)
	tick()
	openFixed(t, app, "toko", "https://toko.contoh.com", 200)
	tick()
	openFixed(t, app, "toko", "", 200)
	tick()
	openFixed(t, app, "toko", "https://toko.contoh.com", 200)
	tick()
	openFixed(t, app, "toko", "https://belanja.contoh.com", 200)
	tick()
	o.Advance(overview.AlertsTTL + time.Second)
	list, _ := overview.CurrentAlerts(app)
	for _, a := range list {
		if a.Code == "public.moved" {
			t.Errorf("alert: %s", a.Detail)
		}
	}
	if n.f.n() != 0 {
		t.Errorf("%d messages, the last one: %+v", n.f.n(), n.f.last())
	}
}
