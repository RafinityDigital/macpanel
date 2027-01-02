package server_test

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// doorsForCopies: what would take a copy out of its box, or run its code outside. {copy} in the body is the name.
var doorsForCopies = map[string]string{
	"POST /settings": `{"mode":"php","target":"{www}/proj/public","php":"8.4","preset":"laravel","max_body_mb":10,"read_timeout_s":60}`,
	"POST /config":   `{"content":"x","sha":"x"}`, "POST /restore": `{"id":1}`, "POST /clone": `{"dst":"baru"}`,
	"POST /hook": `{"enabled":true,"branch":"main","steps":["git_pull"]}`, "POST /hook/remove": `{}`,
	"POST /deploy": `{"steps":["git_pull"]}`, "POST /deploy/rollback": `{"id":"20260101-000000","what":"code"}`, "POST /deploy/key": `{"use":"deploy"}`,
	"POST /laravel": `{"db":"mariadb"}`, "GET /laravel": "", "POST /queue": `{"action":"retry"}`, "GET /queue": "", "POST /remove": `{"confirm":"{copy}"}`,
}

func TestDoorsThatAreClosedForCopies(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.Stepup()
	call := func(door, site string) (int, string) {
		method, path, _ := strings.Cut(door, " ")
		if method == "GET" {
			return o.GetJSON("/api/sites/" + site + path)
		}
		return o.Post("/api/sites/"+site+path, strings.NewReplacer("{copy}", site, "{www}", o.App.Wwwroot).Replace(doorsForCopies[door]))
	}
	conf := o.SiteConf(loginCopy)
	closed := func(when, site string, except ...string) {
		t.Helper()
		before := o.Calls()
		for door := range doorsForCopies {
			if len(except) > 0 && door == except[0] {
				continue
			}
			if code, b := call(door, site); code != 409 || !strings.Contains(b, "err.sites.copy_") {
				t.Errorf("%s: %s on %s: %d %s", when, door, site, code, b)
			}
		}
		o.App.BG.Wait()
		if got := ranSince(o, before); got != "" {
			t.Errorf("%s: ran %s", when, got)
		}
	}
	closed("recorded", loginCopy)
	o.SetCopies("{rusak") // nobody knows which site is a copy, so none is changed
	closed("record damaged", loginCopy)
	closed("record damaged", "demo")
	o.SetCopies("") // lost: its config still says that it runs closed off
	closed("record lost", loginCopy, "POST /remove")
	if o.SiteConf(loginCopy) != conf {
		t.Error("the config of the copy changed")
	}
	o.SetCopies(testenv.PreviewRecord)
	for door := range doorsForCopies {
		if code, b := call(door, "demo"); strings.Contains(b, "err.sites.copy_closed") || strings.Contains(b, "err.sites.copy_record") {
			t.Errorf("%s is closed for a normal site: %d %s", door, code, b)
		}
	}
	o.App.BG.Wait()
	// Its .env, its log and its public address stay open: that is where somebody puts test keys, and finds out why it fails.
	for _, p := range []string{"/env", "/logs?kind=access", "/settings", "/public"} {
		if code, b := o.GetJSON("/api/sites/" + loginCopy + p); code == 409 {
			t.Errorf("%s: %d %s", p, code, b)
		}
	}
}

func TestANewSiteCannotTakeTheNameOfACopy(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.Stepup()
	if err := os.Remove(o.App.SiteFile(ongkirCopy)); err != nil { // only half removed: the record is all that is left
		t.Fatal(err)
	}
	before := o.Calls()
	for path, body := range map[string]string{
		"/api/sites": `{"name":"{n}","target":"3000"}`, "/api/sites/new": `{"name":"{n}"}`, "/api/sites/git": `{"name":"{n}","url":"https://github.com/tim/toko"}`,
		"/api/installer": `{"kind":"laravel","name":"{n}"}`, "/api/sites/demo/clone": `{"dst":"{n}"}`,
	} {
		if code, b := o.Post(path, strings.Replace(body, "{n}", ongkirCopy, 1)); code != 409 || !strings.Contains(b, "err.sites.copy_name") {
			t.Errorf("%s: %d %s", path, code, b)
		}
	}
	o.App.BG.Wait()
	if got := ranSince(o, before); got != "" {
		t.Errorf("ran %s", got)
	}
}

func TestOperatorsReachOnlyTheCopiesOfTheirOwnSites(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	st := o.App.Store
	// A copy of api, which is the site of somebody else.
	o.SetCopies(strings.Replace(testenv.PreviewRecord, `"copies":{`, `"copies":{"api-main":{"parent":"api","branch":"main","data":"copy","state":"ok","commit":"1111111","created":1799990000},`, 1))
	if err := os.WriteFile(o.App.SiteFile("api-main"), []byte("server { root "+o.App.Wwwroot+"/api-main; }"), 0o600); err != nil {
		t.Fatal(err)
	}
	st.CreateAccount("budi", "x", []byte("x"), store.RoleViewer, 1)
	o.Stepup()
	if code, b := o.Post("/api/accounts/budi/role", `{"role":"`+manager+`","sites":["demo","`+loginCopy+`"]}`); code != 400 {
		t.Errorf("a copy cannot be given by itself: %d %s", code, b)
	}
	if code, b := o.Post("/api/accounts/budi/role", `{"role":"`+manager+`","sites":["demo"]}`); code != 200 {
		t.Fatal(code, b)
	}
	uid := st.GetUser("budi").ID
	if _, err := st.DB.Exec("UPDATE users SET must_change=0"); err != nil {
		t.Fatal(err)
	}
	// Left behind by a site of the same name that was removed in Terminal.
	if _, err := st.DB.Exec("INSERT INTO operator_access(user_id,kind,name) VALUES(?,'site','api-main')", uid); err != nil {
		t.Fatal(err)
	}
	push := st.AddJob("webhook", "webhook_preview "+ongkirCopy+" abcdef1", "gagal", "keluaran push", 1, o.Now())
	other := st.AddJob("webhook", "webhook_preview api-main abcdef1", "gagal", "keluaran lain", 1, o.Now())
	tok, ss := st.NewSession(uid, "full", o.Now())
	o.Cookie, o.Csrf = tok, ss.CSRF

	for p, want := range map[string]int{
		"/api/sites/demo/previews": 200, "/api/sites/demo/previews/check": 200, "/api/sites/demo/previews/branches": 200, "/api/sites/" + loginCopy + "/settings": 200,
		"/api/sites/api/previews": 403, "/api/sites/api/previews/check": 403, "/api/sites/api/previews/branches": 403, "/api/sites/api-main/env": 403, "/api/sites/api-main/logs?kind=access": 403,
		fmt.Sprint("/api/jobs/", push): 200, fmt.Sprint("/api/jobs/", other): 404,
	} {
		if code, b := o.GetJSON(p); code != want {
			t.Errorf("GET %s: %d, want %d: %.160s", p, code, want, b)
		}
	}
	if _, b := o.GetJSON("/api/sites"); !strings.Contains(b, loginCopy) || strings.Contains(b, "api-main") {
		t.Errorf("sites: %s", b)
	}
	own := [][2]string{
		{"/api/sites/demo/previews", `{"branch":"feature/keranjang","data":"copy"}`}, {"/api/sites/demo/previews/settings", `{"auto":true}`}, {"/api/sites/" + loginCopy + "/preview/update", `{}`},
		{"/api/sites/" + loginCopy + "/preview/refill", `{}`}, {"/api/sites/" + ongkirCopy + "/preview/remove", `{"confirm":"` + ongkirCopy + `"}`},
	}
	before := o.Calls()
	for _, x := range own { // all of these want the password again
		if code, b := o.Post(x[0], x[1]); code != 403 || !strings.Contains(b, "kata sandi ulang") {
			t.Errorf("without the password %s: %d %s", x[0], code, b)
		}
	}
	st.SetStepUp(st.GetSession(tok, o.Now(), 0).ID, o.Now().Add(time.Hour))
	for _, x := range [][2]string{
		{"/api/sites/api/previews", `{"branch":"x","data":"copy"}`}, {"/api/sites/api/previews/settings", `{"auto":true}`}, {"/api/sites/api-main/preview/update", `{}`}, {"/api/sites/api-main/preview/refill", `{}`},
		{"/api/sites/api-main/preview/keep", `{}`}, {"/api/sites/api-main/preview/remove", `{"confirm":"api-main"}`}, {"/api/sites/api-main/env", `{"content":"A=1"}`}, {"/api/sites/api-main/disable", `{}`},
		// Of their own site, but for an admin only.
		{"/api/sites/" + loginCopy + "/preview/net", `{"for":"1h"}`}, {"/api/sites/" + loginCopy + "/preview/net", `{"for":"off"}`},
		{"/api/sites/" + loginCopy + "/public/on", `{"ttl_min":60,"ack":true,"real_data":true}`}, {"/api/sites/" + loginCopy + "/public/fixed", `{"host":"x","ack":true,"real_data":true}`},
		{"/api/sites/demo/remove", `{"confirm":"demo","copies":["` + loginCopy + `","` + ongkirCopy + `"]}`},
	} {
		if code, b := o.Post(x[0], x[1]); code != 403 {
			t.Errorf("POST %s: %d %s", x[0], code, b)
		}
	}
	if got := ranSince(o, before); got != "" {
		t.Errorf("a refused request ran %s", got)
	}
	for _, x := range own {
		if code, b := o.Post(x[0], x[1]); code/100 != 2 {
			t.Errorf("POST %s: %d %s", x[0], code, b)
		}
	}
	o.App.BG.Wait()
	o.SetCopies("{rusak") // unknown whose copy it is
	if code, _ := o.GetJSON("/api/sites/" + loginCopy + "/settings"); code != 403 {
		t.Errorf("with a damaged record: %d", code)
	}
}

func TestTokensAndCopies(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.Stepup()
	read, _ := o.MkToken("read")
	operate, _ := o.MkToken("operate")
	full, _ := o.MkToken("full")
	copyPath := "/api/sites/" + ongkirCopy + "/preview/"
	for _, c := range []struct {
		method, path, body, tok string
		code                    int
	}{
		{"GET", "/api/sites/demo/previews", "", read, 200}, {"POST", copyPath + "keep", `{}`, read, 403}, {"POST", copyPath + "keep", `{}`, operate, 200},
		{"POST", copyPath + "update", `{}`, operate, 403}, {"POST", copyPath + "update", `{}`, full, 202}, {"POST", "/api/sites/demo/previews", `{"branch":"x","data":"empty"}`, operate, 403},
		{"POST", copyPath + "net", `{"for":"1h"}`, full, 403}, {"POST", copyPath + "net", `{"for":"off"}`, full, 403},
	} {
		if code, b := o.Bearer(c.method, c.path, c.body, c.tok); code != c.code {
			t.Errorf("%s %s: %d, want %d: %s", c.method, c.path, code, c.code, b)
		}
	}
	o.App.BG.Wait()
	if strings.Contains(o.Calls(), "[net]") {
		t.Error("a token opened a copy to the outside")
	}
}

// Removing a site takes its copies along, so whoever confirms has seen each of them.
func TestRemovingASiteNamesItsCopies(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.Stepup()
	before := o.Calls()
	for _, copies := range []string{"", `,"folder":true`, `,"copies":["` + loginCopy + `"]`, `,"copies":["` + loginCopy + `","` + ongkirCopy + `","demo-lain"]`} {
		if code, b := o.Post("/api/sites/demo/remove", `{"confirm":"demo"`+copies+`}`); code != 409 || !strings.Contains(b, "err.sites.copy_changed") {
			t.Errorf("%s: %d %s", copies, code, b)
		}
	}
	if got := ranSince(o, before); got != "" {
		t.Fatalf("ran %s", got)
	}
	auth := filepath.Join(o.App.NginxDir, "auth")
	if err := os.MkdirAll(auth, 0o755); err != nil {
		t.Fatal(err)
	}
	for _, n := range []string{"demo", loginCopy, ongkirCopy} {
		if err := os.Remove(o.App.SiteFile(n)); err != nil { // what the fake lab does not do
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(auth, n+".htpasswd"), []byte("a:b\n"), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(o.App.SiteFile("demo"), []byte("server { root /x; }"), 0o600); err != nil {
		t.Fatal(err)
	}
	code, b := o.Post("/api/sites/demo/remove", `{"confirm":"demo","copies":["`+ongkirCopy+`","`+loginCopy+`"]}`)
	o.App.BG.Wait()
	if got := strings.TrimSpace(ranSince(o, before)); code != 202 || got != "[site][remove][demo]" {
		t.Errorf("%d %s ran %s", code, b, got)
	}
	if code, b := o.Post("/api/sites/api/remove", `{"confirm":"api","copies":["`+loginCopy+`"]}`); code != 409 {
		t.Errorf("a site without copies: %d %s", code, b)
	}
}

func TestAPublicAddressForACopyWithRealData(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.Stepup()
	before := o.Calls()
	for path, body := range map[string]string{"/public/on": `{"ttl_min":60,"ack":true}`, "/public/fixed": `{"host":"uji","ack":true}`} {
		if code, b := o.Post("/api/sites/"+loginCopy+path, body); code != 400 || !strings.Contains(b, "err.sites.copy_real_data") || !strings.Contains(b, `"site":"demo"`) {
			t.Errorf("%s without saying so: %d %s", path, code, b)
		}
	}
	if got := ranSince(o, before); got != "" {
		t.Errorf("ran %s", got)
	}
	for path, body := range map[string]string{"/public/on": `{"ttl_min":60,"ack":true,"real_data":true}`, "/public/fixed": `{"host":"uji","ack":true,"real_data":true}`} {
		if code, b := o.Post("/api/sites/"+loginCopy+path, body); code != 200 {
			t.Errorf("%s: %d %s", path, code, b)
		}
	}
	// Without a database, but with the files that customers uploaded.
	o.SetCopies(strings.Replace(testenv.PreviewRecord, `"data":"empty"`, `"data":"empty","uploads":true`, 1))
	if code, b := o.Post("/api/sites/"+ongkirCopy+"/public/on", `{"ttl_min":60,"ack":true}`); code != 400 || !strings.Contains(b, "err.sites.copy_real_data") {
		t.Errorf("uploaded files: %d %s", code, b)
	}
	o.SetCopies(testenv.PreviewRecord)
	// Started empty: the usual confirmation is enough, as for a normal site.
	if code, b := o.Post("/api/sites/"+ongkirCopy+"/public/on", `{"ttl_min":60,"ack":true}`); code != 200 {
		t.Errorf("%d %s", code, b)
	}
}
