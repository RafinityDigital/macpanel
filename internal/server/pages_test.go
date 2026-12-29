package server_test

import (
	"compress/gzip"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/traffic"
)

func TestPagesOfASiteAreCheckedBeforeTheyReachTheCommand(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	for _, c := range [][2]string{{"maintenance", `{"on":true}`}, {"pages", `{"code":"404","html":"<p>x</p>"}`}} {
		if code, _ := o.Post("/api/sites/demo/"+c[0], c[1]); code != 403 {
			t.Fatalf("%s without the password: %d", c[0], code)
		}
	}
	o.Stepup()
	if err := os.WriteFile(o.App.SiteFile("panel"), []byte("server {}"), 0o600); err != nil {
		t.Fatal(err)
	}
	for _, c := range [][3]string{
		{"demo", "pages", `{"code":"200","html":"<p>"}`}, {"demo", "pages", `{"code":"--x","html":"<p>"}`}, {"demo", "pages", `{"code":"404","html":"halo"}`}, {"demo", "pages", `{"code":"404","html":"<p>\u0000"}`},
		{"demo", "pages", `{"code":"404","html":"<p>` + strings.Repeat("a", 64<<10) + `"}`}, {"panel", "pages", `{"code":"404","html":"<p>"}`},
		{"demo", "maintenance", `{"on":true,"note":"` + strings.Repeat("é", 301) + `"}`}, {"demo", "maintenance", `{"on":true,"note":"a\u001bb"}`}, {"panel", "maintenance", `{"on":true}`},
	} {
		if code, b := o.Post("/api/sites/"+c[0]+"/"+c[1], c[2]); code != 400 {
			t.Errorf("%.80v: %d %s", c, code, b)
		}
	}
	if strings.Contains(o.Calls(), "[pages]") {
		t.Fatal(o.Calls())
	}
	o.Post("/api/sites/demo/maintenance", `{"on":true,"note":" --x\r\n$(id) "}`)
	o.Post("/api/sites/demo/maintenance", `{"on":false}`)
	o.Post("/api/sites/demo/pages", `{"code":"404","html":" <p>$host</p> "}`)
	o.Post("/api/sites/demo/pages", `{"code":"404","html":" "}`)
	for _, want := range []string{"[pages][maintenance][demo][on][--note-stdin]", "[pages][maintenance][demo][off][--note-stdin]", "[pages][set][demo][404]", "[pages][reset][demo][404]"} {
		if !strings.Contains(o.Calls(), want) {
			t.Errorf("%s missing in %s", want, o.Calls())
		}
	}
	if strings.Contains(o.Calls(), "404][<p>") || !strings.Contains(o.Calls(), "[404] STDIN=[<p>$host</p>]") || !strings.Contains(o.Calls(), "[--note-stdin] STDIN=[--x]") {
		t.Error("what the owner writes goes through stdin, not through the arguments: " + o.Calls())
	}
}

func TestPagesAreReadFromTheSettingsFile(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	read := func() (d struct {
		Maint, Public bool
		Note          string
		HTML          map[string]string
	}) {
		t.Helper()
		if code, b := o.GetJSON("/api/sites/demo/pages"); code != 200 || json.Unmarshal([]byte(b), &d) != nil || d.HTML == nil {
			t.Fatalf("%d %s", code, b)
		}
		return d
	}
	if d := read(); d.Maint || d.Public {
		t.Fatalf("nothing was set: %+v", d)
	}
	for f, s := range map[string]string{"guard/guard.json": `{"sites":{},"pages":{"demo":{"maint":true,"note":"nanti","html":{"404":"<p>x</p>"}}}}`, "public/public-demo.conf": ""} {
		p := filepath.Join(o.App.NginxDir, f)
		if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(p, []byte(s), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	if d := read(); !d.Maint || !d.Public || d.Note != "nanti" || d.HTML["404"] != "<p>x</p>" {
		t.Fatalf("%+v", d)
	}
	for _, s := range sites.ListSiteRows(o.App) {
		if s.Maint != (s.Name == "demo") {
			t.Errorf("%s: %v", s.Name, s.Maint)
		}
	}
	// One value of the wrong kind costs only itself, wherever it is.
	for _, c := range []struct{ file, note, html string }{
		{`{"sites":5,"ips":5,"pages":{"api":5,"demo":{"maint":true,"note":"nanti","html":{"404":"<p>x</p>"}}}}`, "nanti", "<p>x</p>"},
		{`{"pages":{"api":{"maint":5,"html":[]},"demo":{"note":["nanti"],"html":{"404":"<p>x</p>","503":5},"maint":true}},"sites":[]}`, "", "<p>x</p>"},
		{`{"pages":{"demo":{"html":5,"note":"nanti","maint":true}}}`, "nanti", ""},
	} {
		if err := os.WriteFile(filepath.Join(o.App.NginxDir, "guard/guard.json"), []byte(c.file), 0o600); err != nil {
			t.Fatal(err)
		}
		if d := read(); !d.Maint || d.Note != c.note || d.HTML["404"] != c.html || len(d.HTML) > 1 {
			t.Errorf("%s: %+v", c.file, d)
		}
	}
	if err := os.WriteFile(filepath.Join(o.App.NginxDir, "guard/guard.json"), []byte("{"), 0o600); err != nil {
		t.Fatal(err)
	}
	if d := read(); d.Maint {
		t.Fatal("a damaged file")
	}
}

func TestARequestIsFoundByTheNumberOnItsErrorPage(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	f := traffic.LogFile(o.App)
	if err := os.MkdirAll(filepath.Dir(f), 0o755); err != nil {
		t.Fatal(err)
	}
	line := func(uri, id string) string {
		return strings.Replace(logLine(o.App.Now(), "toko.lab", "203.0.113.5", uri, 403, "", "ip", ""), "}\n", `,"i":"`+id+"\"}\n", 1)
	}
	if err := os.WriteFile(f, []byte(line(`/x?q=\"i\":\"aaaaaaaa\"`, "11111111")+line("/masuk?token=RAHASIA", "7f3a91c0")), 0o600); err != nil {
		t.Fatal(err)
	}
	h, err := os.Create(f + ".1.gz")
	if err != nil {
		t.Fatal(err)
	}
	z := gzip.NewWriter(h)
	_, _ = z.Write([]byte(line("/lama", "aaaaaaaa")))
	_ = z.Close()
	_ = h.Close()
	for id, want := range map[string]string{"7F3A91C0": `"path":"/masuk"`, "aaaaaaaa": `"path":"/lama"`, "22222222": `"row":null`} {
		if code, b := o.GetJSON("/api/waf/request?id=" + id); code != 200 || !strings.Contains(b, want) || strings.Contains(b, "RAHASIA") {
			t.Errorf("%s: %d %s", id, code, b)
		}
	}
	for _, id := range []string{"", "7f3a91c", "7f3a91c0a", ".*", "7f3a91cg"} {
		if code, _ := o.GetJSON("/api/waf/request?id=" + id); code != 400 {
			t.Errorf("%q: %d", id, code)
		}
	}
}
