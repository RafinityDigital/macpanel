package server_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Site sources: new folder, existing folder, git repository, and deleting the folder. What `lab` does is tested in cli/tests/test_site_sources.py.

func TestSiteSourcesRefuseBadInputBeforeRunningLab(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	before := o.Calls()
	fp := `"SHA256:QUFBQSBiYXJpcyBjb250b2ggdW50dWsgdGVzIHNhamE"`
	for _, c := range [][2]string{
		{"/api/sites/new", `{"name":"panel"}`},
		{"/api/sites/new", `{"name":"` + strings.Repeat("x", 31) + `"}`},
		{"/api/sites/new", `{"name":"toko","php":"8.1"}`},
		{"/api/sites/new", `{"name":"toko","php":"none"}`},
		{"/api/sites/git", `{"name":"toko","url":""}`},
		{"/api/sites/git", `{"name":"toko","url":"file:///etc"}`},
		{"/api/sites/git", `{"name":"toko","url":"ext::sh -c id"}`},
		{"/api/sites/git", `{"name":"toko","url":"--upload-pack=id"}`},
		{"/api/sites/git", `{"name":"toko","url":"git@-oProxyCommand=id:a/b"}`},
		{"/api/sites/git", `{"name":"toko","url":"http://git.contoh.example/a/b"}`},
		{"/api/sites/git", `{"name":"toko","url":"https://git.contoh.example/../b"}`},
		{"/api/sites/git", `{"name":"toko","url":"https://git.contoh.example/a/b\n"}`},
		{"/api/sites/git", `{"name":"toko","url":"https://git.contoh.example/a/b","branch":"--x"}`},
		{"/api/sites/git", `{"name":"toko","url":"https://git.contoh.example/a/b","branch":"a..b"}`},
		{"/api/sites/git", `{"name":"toko","url":"https://git.contoh.example/a/b","php":"7"}`},
		{"/api/sites/replaced", `{"id":"../toko-20260101-000000","action":"restore"}`},
		{"/api/sites/replaced", `{"id":"toko","action":"restore"}`},
		{"/api/sites/replaced", `{"id":"toko-20260101-000000","action":"hapus"}`},
		{"/api/sites/replaced", `{"id":"toko-20260101-000000","action":"purge","confirm":"lain"}`},
		{"/api/deploy/key", `{"site":"../x"}`},
		{"/api/deploy/host/check", `{"host":"-oProxyCommand=id"}`},
		{"/api/deploy/host/check", `{"host":"a..b"}`},
		{"/api/deploy/host/accept", `{"host":"-x","fingerprint":` + fp + `}`},
		{"/api/deploy/host/accept", `{"host":"git.contoh.example","fingerprint":"SHA256:x"}`},
		{"/api/sites/demo/deploy/key", `{"use":"lain"}`},
		{"/api/sites/panel/deploy/key", `{"use":"deploy"}`},
		{"/api/sites/demo/laravel", `{"db":"sqlite"}`},
		{"/api/sites/panel/laravel", `{}`},
		{"/api/sites", `{"name":"web","target":"~/tidak/ada/dist","build":true}`},
	} {
		if code, body := o.Post(c[0], c[1]); code != 400 && code != 404 {
			t.Errorf("%s %s -> %d %s", c[0], c[1], code, body)
		}
	}
	if o.Calls() != before {
		t.Fatalf("lab terpanggil: %s", o.Calls()[len(before):])
	}
}

// A token inside the address (https://TOKEN@host/...) must not be left anywhere: response, job history, audit log, or process arguments.
func TestGitAddressWithCredentialsIsRefusedAndNotRecorded(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	for _, url := range []string{"https://orang:RAHASIA9@git.contoh.example/a/b", "https://RAHASIA9@git.contoh.example/a/b", "ssh://git:RAHASIA9@git.contoh.example/a", "https://git.contoh.example/a/b?token=RAHASIA9", "https://git.contoh.example/a/b#RAHASIA9"} {
		c, b := o.Post("/api/sites/git", `{"name":"toko","url":"`+url+`"}`)
		if c != 400 || !strings.Contains(b, "err.sites.repository_address_credentials") || strings.Contains(b, "RAHASIA9") {
			t.Errorf("%s -> %d %s", url, c, b)
		}
	}
	_, jobs := o.GetJSON("/api/jobs")
	_, audit := o.GetJSON("/api/audit")
	if all := o.Calls() + jobs + audit; strings.Contains(all, "RAHASIA9") {
		t.Fatalf("the token was stored: %s", all)
	}
}

func TestGitCloneRunsAsAJobAndKeepsAPartialResult(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$1 $2 $3" in "site clone api") echo "SEBAGIAN BERHASIL. x"; exit 3;; *) echo "OK: x";; esac`)
	o.Stepup()
	c, b := o.Post("/api/sites/git", `{"name":"toko","url":"git@git.contoh.example:tim/toko.git","branch":"rilis/1","php":"8.4"}`)
	if c != 200 && c != 202 {
		t.Fatalf("%d %s", c, b)
	}
	if j := o.WaitJob(testenv.JobID(t, b)); j.Status != "ok" || j.Action != "site_git toko <- git@git.contoh.example:tim/toko.git" {
		t.Errorf("%+v", j)
	}
	if want := "CALL:[site][clone][toko][git@git.contoh.example:tim/toko.git][--branch][rilis/1][--php][8.4]"; !strings.Contains(o.Calls(), want) {
		t.Errorf("argv: %s", o.Calls())
	}
	_, b = o.Post("/api/sites/git", `{"name":"api","url":"https://git.contoh.example/tim/api"}`)
	if j := o.WaitJob(testenv.JobID(t, b)); j.Status != "sebagian" {
		t.Errorf("the code is there but the site is not: want a partial result, got %q", j.Status)
	}
}

func TestNewSiteForgetsWhatAnOlderSiteOfThatNameLeft(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	testenv.SetupHook(t, o)
	if err := os.Remove(filepath.Join(o.App.SitesDir, "demo.conf")); err != nil { // removed in a terminal: its webhook is still stored in the panel
		t.Fatal(err)
	}
	if c, b := o.Post("/api/sites/new", `{"name":"demo","php":"8.4","apache":true}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[site][new][demo][--php][8.4][--apache]") {
		t.Errorf("argv: %s", o.Calls())
	}
	if h := o.App.Store.GetHook("demo"); h != nil {
		t.Error("the new site inherited the webhook of the old one")
	}
}

func TestRemovingASiteTakesItsFolderOnlyWhenAsked(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	testenv.SetupHook(t, o)
	conf := filepath.Join(o.App.SitesDir, "demo.conf")
	if c, _ := o.Post("/api/sites/demo/remove", `{"confirm":"salah","folder":true}`); c != 400 {
		t.Errorf("without retyping the name: %d", c)
	}
	if c, b := o.Post("/api/sites/demo/remove", `{"confirm":"demo"}`); c != 200 || strings.Contains(o.Calls(), "--delete-folder") {
		t.Fatalf("the folder must stay by default: %d %s", c, b)
	}
	// The fake lab left the config in place, so the webhook is still stored; the next run really removes the site.
	o.SetLab("#!/bin/sh\necho \"$*\" >> " + filepath.Join(o.Home, "argv") + "\nrm -f " + conf + "\necho 'OK: x'\n")
	_, b := o.Post("/api/sites/demo/remove", `{"confirm":"demo","folder":true,"permanent":true}`)
	if j := o.WaitJob(testenv.JobID(t, b)); j.Status != "ok" || j.Action != "site_remove_folder demo" {
		t.Errorf("%+v", j)
	}
	o.App.BG.Wait()
	argv, _ := os.ReadFile(filepath.Join(o.Home, "argv"))
	if !strings.Contains(string(argv), "site remove demo --delete-folder --permanent") {
		t.Errorf("argv: %s", argv)
	}
	if o.App.Store.GetHook("demo") != nil {
		t.Error("the webhook of a removed site is still stored")
	}
}

// dist/ is usually not in git: a build folder that does not exist yet may be chosen, but only inside a project that does exist in wwwroot.
func TestBuildFolderThatDoesNotExistYet(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	proj := filepath.Join(o.App.Wwwroot, "proj")
	for target, ok := range map[string]bool{proj + "/dist": true, proj + "/rahasia": false, o.App.Wwwroot + "/tidak-ada/dist": false, o.App.Wwwroot + "/escape/dist": false, o.Home + "/outside/dist": false, proj + "/../../outside/dist": false} {
		c, b := o.Post("/api/sites", `{"name":"web","target":"`+target+`","build":true}`)
		if (c == 200) != ok {
			t.Errorf("%s -> %d %s", target, c, b)
		}
	}
	if c, _ := o.Post("/api/sites", `{"name":"web","target":"`+proj+`/dist"}`); c != 400 {
		t.Error("without build:true a missing folder is still refused")
	}
	if !strings.Contains(o.Calls(), "[site][add][web]["+proj+"/dist][--build]") {
		t.Errorf("argv: %s", o.Calls())
	}
}

// The .env tab must point to the same project folder as the Deploy tab: next to dist/, not inside it (which visitors can open).
func TestEnvFileOfABuiltSiteIsBesideTheServedFolder(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	proj := filepath.Join(o.App.Wwwroot, "web")
	os.MkdirAll(filepath.Join(proj, "dist"), 0o755)
	os.WriteFile(filepath.Join(proj, "package.json"), []byte("{}"), 0o600)
	os.WriteFile(filepath.Join(proj, ".env"), []byte("VITE_NAMA=contoh\n"), 0o600)
	os.WriteFile(filepath.Join(o.App.SitesDir, "web.conf"), []byte("server {\n    root "+proj+"/dist;\n}"), 0o600)
	if c, b := o.GetJSON("/api/sites/web/env"); c != 200 || !strings.Contains(b, "VITE_NAMA=contoh") {
		t.Errorf("%d %s", c, b)
	}
}

// A site that only forwards has no .env here, which is a fact about the site and not an error. A Go, Python or Next.js project is forwarded to as well, but `lab` made its folder.
func TestEnvOfASiteThatOnlyForwards(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	folder := func(site string) bool {
		t.Helper()
		c, b := o.GetJSON("/api/sites/" + site + "/settings")
		var s struct{ Folder *bool }
		if c != 200 || json.Unmarshal([]byte(b), &s) != nil || s.Folder == nil {
			t.Fatalf("%s: %d %s", site, c, b)
		}
		return *s.Folder
	}
	proxy := "server {\n    location / { proxy_pass http://127.0.0.1:3000; }\n}"
	for _, site := range []string{"router", "public", "keluar"} {
		os.WriteFile(filepath.Join(o.App.SitesDir, site+".conf"), []byte(proxy), 0o600)
	}
	if folder("router") {
		t.Error("a proxy without a project has no folder")
	}
	if c, _ := o.GetJSON("/api/sites/router/env"); c != 400 {
		t.Errorf("env of a proxy: %d", c)
	}
	// "public" as the name of the project: its .env is in it, not in the folder above, where all sites are
	app := filepath.Join(o.App.Wwwroot, "public")
	os.MkdirAll(app, 0o755)
	if folder("public") {
		t.Error("a folder with the same name is not proof of a project")
	}
	os.WriteFile(filepath.Join(app, ".macpanel.json"), []byte("{}"), 0o600)
	os.WriteFile(filepath.Join(app, ".env"), []byte("PORT_APLIKASI=3000\n"), 0o600)
	if c, b := o.GetJSON("/api/sites/public/env"); !folder("public") || c != 200 || !strings.Contains(b, "PORT_APLIKASI=3000") {
		t.Errorf("env of a project: %d %s", c, b)
	}
	// a link that leaves wwwroot is refused, also with the file in it
	out := t.TempDir()
	os.WriteFile(filepath.Join(out, ".macpanel.json"), []byte("{}"), 0o600)
	os.WriteFile(filepath.Join(out, ".env"), []byte("LUAR=rahasia\n"), 0o600)
	os.Symlink(out, filepath.Join(o.App.Wwwroot, "keluar"))
	if c, b := o.GetJSON("/api/sites/keluar/env"); c != 400 || strings.Contains(b, "rahasia") {
		t.Errorf("link to outside: %d %s", c, b)
	}
	if !folder("demo") {
		t.Error("a served site has a folder")
	}
}

func TestDeployKeyAnswersThePublicKeyIntact(t *testing.T) {
	// Scrub masks 68 letters in a row as a secret; `lab` writes them with \u so they arrive intact (public.dump).
	o := testenv.NewOpsEnv(t, `printf '{"exists":true,"own":false,"key":"ssh-ed25519 \\u0041\\u0041\\u0041\\u0041C3Nz x"}'`)
	c, b := o.Post("/api/deploy/key", `{"site":""}`)
	if c != 200 || !strings.Contains(b, "ssh-ed25519 AAAAC3Nz x") {
		t.Fatalf("%d %s", c, b)
	}
	if !strings.Contains(o.Calls(), "CALL:[deploy][key][--json][--create]") {
		t.Errorf("argv: %s", o.Calls())
	}
	if c, b := o.GetJSON("/api/deploy/key?site=demo"); c != 200 || !strings.Contains(o.Calls(), "CALL:[deploy][key][--json][--site][demo]") {
		t.Errorf("%d %s", c, b)
	}
	if c, _ := o.GetJSON("/api/deploy/key?site=../x"); c != 400 {
		t.Errorf("invalid site name: %d", c)
	}
	if _, au := o.GetJSON("/api/audit"); !strings.Contains(au, "deploy_key") {
		t.Errorf("creating the key is not in the audit log: %s", au)
	}
}

// DeployInfo is a typed copy of what `macpanel deploy info` prints: a field that is missing there never reaches the Deploy tab, and nothing else complains.
func TestDeployInfoPassesOnEveryField(t *testing.T) {
	info := `{"site":"demo","dir":"/srv/www/demo","php":"8.4","laravel":true,"steps":[{"id":"git_pull","label":"git pull","on":true}],` +
		`"git":{"branch":"main","commit":"a1b2c3d x","dirty":true,"remote":true,"host":"git.contoh.example","path":"tim/toko.git","ssh":true,"deploy_key":true,"key_lost":true}}`
	o := testenv.NewOpsEnv(t, "printf '%s' '"+info+"'")
	c, b := o.GetJSON("/api/sites/demo/deploy")
	var want, got map[string]any
	if json.Unmarshal([]byte(info), &want) != nil || json.Unmarshal([]byte(b), &got) != nil || c != 200 || !reflect.DeepEqual(got, want) {
		t.Errorf("%d\ngot  %s\nwant %s", c, b, info)
	}
}

// The reason from `lab` (server not answering, not a Laravel project) must reach the screen, not "failed to read".
func TestLabReasonsReachTheScreen(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$1 $2" in
"deploy host") echo "macpanel: server SSH di git.contoh.example tidak menjawab; periksa alamatnya dan sambungan internet" >&2; exit 1;;
"laravel status") echo "macpanel: situs ini bukan proyek Laravel yang dilayani PHP" >&2; exit 1;; esac`)
	if c, b := o.Post("/api/deploy/host/check", `{"host":"git.contoh.example"}`); c != 502 || !strings.Contains(b, "tidak menjawab") {
		t.Errorf("%d %s", c, b)
	}
	if c, b := o.GetJSON("/api/sites/demo/laravel"); c != 502 || !strings.Contains(b, "bukan proyek Laravel") {
		t.Errorf("%d %s", c, b)
	}
}
