package server_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Matriks situs di sisi panel: tiap jenis situs persis seperti yang ditulis addsite.sh. Contohnya dijaga sama oleh cli/tests/test_site_matrix.py.

type siteEnv interface {
	Post(path, body string) (int, string)
	GetJSON(path string) (int, string)
	SiteConf(name string) string
	Calls() string
	Stepup()
}

const goldenSites = "../../cli/tests/golden/sites/"

// putSite memasang contoh config jenis kind sebagai situs `toko` di lingkungan uji.
func putSite(t *testing.T, o any, home, kind string) {
	t.Helper()
	a := testenv.AppOf(o)
	b, err := os.ReadFile(goldenSites + kind + ".conf")
	if err != nil {
		t.Fatal(err)
	}
	r := strings.NewReplacer("{NGINX}", a.NginxDir, "{CERTS}", a.CertDir, "{PROJECT}", filepath.Join(home, "Developer/proj"), "{BREW}", "/opt/homebrew")
	conf, vhost, _ := strings.Cut(r.Replace(string(b)), "=== vhost\n")
	os.MkdirAll(a.ApacheDir, 0o755)
	os.MkdirAll(filepath.Join(a.NginxDir, "snippets"), 0o755)
	for _, f := range []string{"nginx.conf", "snippets/proxy.conf"} {
		src, err := os.ReadFile("../../nginx/" + f)
		if err != nil {
			t.Fatal(err)
		}
		os.WriteFile(filepath.Join(a.NginxDir, f), src, 0o644)
	}
	os.WriteFile(a.SiteFile("toko"), []byte(conf), 0o644)
	if vhost != "" {
		os.WriteFile(filepath.Join(a.ApacheDir, "toko.conf"), []byte(vhost), 0o644)
	}
}

type settingsOut struct {
	Kind  string
	Model *sites.Model
}

func siteSettings(t *testing.T, o siteEnv, name string) settingsOut {
	t.Helper()
	c, b := o.GetJSON("/api/sites/" + name + "/settings")
	var s settingsOut
	if c != 200 || json.Unmarshal([]byte(b), &s) != nil {
		t.Fatalf("settings %s: %d %s", name, c, b)
	}
	return s
}

func saveModel(o siteEnv, name string, m *sites.Model, replace bool) (int, string) {
	b, _ := json.Marshal(m)
	if replace {
		b = append([]byte(`{"replace":true,`), b[1:]...)
	}
	return o.Post("/api/sites/"+name+"/settings", string(b))
}

// Formulir harus menampilkan nilai yang BERLAKU, dan menyimpannya tanpa mengubah apa pun tidak boleh mengubah perilaku situs. Dulu WordPress tampil sebagai
// "laravel" (simpan = wp-login.php dan wp-admin 404), proxy sebagai 10 MB dan 120 detik (yang berlaku 100 MB dan 300 detik).
func TestSavingUnchangedSettingsKeepsEveryKindWorking(t *testing.T) {
	for kind, want := range map[string]struct {
		mode, preset  string
		body, timeout int
		has, hasNot   []string
	}{
		"proxy":  {"proxy", "", 100, 300, []string{"client_max_body_size 100m;", "proxy_read_timeout 300s;", "proxy_pass http://127.0.0.1:3000;"}, []string{`location ~ /\.`}},
		"statis": {"statis", "static", 100, 120, []string{"try_files $uri $uri/ =404;", `location ~ /\.(?!well-known) { return 404; }`}, nil},
		"php":    {"php", "laravel", 64, 120, []string{`location ~ ^/index\.php(/|$) {`, `location ~ \.php$ { return 404; }`, "client_max_body_size 64m;"}, nil},
		"wordpress": {"php", "wordpress", 64, 120, []string{"location ~ \\.php$ {\n        try_files $uri =404;", "/index.php?$args", "fastcgi_read_timeout 120s;"},
			[]string{`location ~ \.php$ { return 404; }`}},
	} {
		t.Run(kind, func(t *testing.T) {
			o := testenv.NewSiteEnv(t)
			putSite(t, o, o.Home, kind)
			s := siteSettings(t, o, "toko")
			if s.Kind != "legacy" || s.Model == nil || s.Model.Mode != want.mode || s.Model.Preset != want.preset || s.Model.MaxBody != want.body || s.Model.ReadTimeout != want.timeout || !s.Model.ForceHTTPS {
				t.Fatalf("formulir tidak menampilkan config yang berlaku: %s %+v", s.Kind, s.Model)
			}
			if c, b := saveModel(o, "toko", s.Model, false); c != 200 {
				t.Fatalf("simpan: %d %s", c, b)
			}
			conf := o.SiteConf("toko")
			for _, x := range want.has {
				if !strings.Contains(conf, x) {
					t.Errorf("hilang setelah simpan: %q\n%s", x, conf)
				}
			}
			for _, x := range want.hasNot {
				if strings.Contains(conf, x) {
					t.Errorf("tidak boleh ada: %q", x)
				}
			}
			if s = siteSettings(t, o, "toko"); s.Kind != "template" {
				t.Errorf("setelah disimpan harus dikenali sebagai buatan panel: %s", s.Kind)
			}
		})
	}
}

// Config yang memuat sesuatu di luar formulir tidak boleh ditimpa diam-diam: dulu situs dari `lab site add` yang diedit manual (atau berwildcard) tetap
// dianggap polos, dan satu simpan membuang editannya.
func TestHandEditedSitesNeedConsentBeforeTheFormOverwritesThem(t *testing.T) {
	for name, edit := range map[string][2]string{
		"location tambahan": {"    location / {", "    location /ws { proxy_pass http://127.0.0.1:3001; }\n    location / {"},
		"header":            {"    location / {", "    add_header X-Frame-Options DENY;\n    location / {"},
		"rewrite":           {"    location / {", "    rewrite ^/lama$ /baru permanent;\n    location / {"},
		"kata sandi dasar":  {"    location / {", "    auth_basic \"Restricted\";\n    location / {"},
		"wildcard":          {"server_name toko.lab;", "server_name toko.lab *.toko.lab;"},
		"proxy subjalur":    {"proxy_pass http://127.0.0.1:3000;", "proxy_pass http://127.0.0.1:3000/app/;"},
		"header di dalam /": {"proxy_pass http://127.0.0.1:3000;", "proxy_pass http://127.0.0.1:3000;\n        proxy_set_header X-A b;"},
	} {
		t.Run(name, func(t *testing.T) {
			o := testenv.NewSiteEnv(t)
			putSite(t, o, o.Home, "proxy")
			a := testenv.AppOf(o)
			edited := strings.ReplaceAll(o.SiteConf("toko"), edit[0], edit[1])
			os.WriteFile(a.SiteFile("toko"), []byte(edited), 0o644)
			s := siteSettings(t, o, "toko")
			if s.Kind != "custom" || s.Model == nil {
				t.Fatalf("harus dikenali sebagai diedit manual dengan nilai formulir terisi: %+v", s)
			}
			if c, b := saveModel(o, "toko", s.Model, false); c != 409 || o.SiteConf("toko") != edited {
				t.Fatalf("tanpa persetujuan: %d %s", c, b)
			}
			if c, b := saveModel(o, "toko", s.Model, true); c != 200 {
				t.Fatalf("dengan persetujuan: %d %s", c, b)
			}
		})
	}
	// Domain tambahan yang bisa diwakili formulir ikut terbaca, bukan hilang.
	o := testenv.NewSiteEnv(t)
	putSite(t, o, o.Home, "php")
	a := testenv.AppOf(o)
	os.WriteFile(a.SiteFile("toko"), []byte(strings.ReplaceAll(o.SiteConf("toko"), "server_name toko.lab;", "server_name toko.lab www.lab;")), 0o644)
	if s := siteSettings(t, o, "toko"); s.Kind != "legacy" || strings.Join(s.Model.Aliases, ",") != "www.lab" {
		t.Errorf("domain tambahan: %+v", s)
	}
}

// Setelah config buatan panel diedit manual, formulir dulu hilang selamanya (model null) padahal server dan UI punya jalur "timpa".
func TestEditedPanelConfigCanReturnToTheForm(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	putSite(t, o, o.Home, "php")
	s := siteSettings(t, o, "toko")
	s.Model.Gzip = true
	if c, b := saveModel(o, "toko", s.Model, false); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	a := testenv.AppOf(o)
	os.WriteFile(a.SiteFile("toko"), []byte(strings.ReplaceAll(o.SiteConf("toko"), "php-fpm-dev-8.4", "php-fpm-dev-8.5")+"# manual\n"), 0o644)
	s = siteSettings(t, o, "toko")
	if s.Kind != "custom" || s.Model == nil || !s.Model.Gzip || s.Model.PHP != "8.5" {
		t.Fatalf("nilai formulir harus dari config yang berlaku: %+v", s)
	}
	if c, _ := saveModel(o, "toko", s.Model, false); c != 409 {
		t.Fatalf("tanpa persetujuan harus 409: %d", c)
	}
	if c, b := saveModel(o, "toko", s.Model, true); c != 200 || !strings.Contains(o.SiteConf("toko"), "php-fpm-dev-8.5.sock") {
		t.Fatalf("%d %s", c, b)
	}
}

// Situs proxy yang disimpan panel versi sebelumnya memuat aturan berkas tersembunyi; ia tetap "buatan panel", bukan "diedit manual".
func TestProxyConfigFromEarlierPanelIsStillOurs(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	o.Post("/api/sites/api/settings", o.GoodModel("proxy"))
	conf := o.SiteConf("api")
	old := strings.Replace(conf, "    location / {", "    location ~ /\\.(?!well-known) { return 404; }\n    location / {", 1)
	if old == conf {
		t.Fatal("contoh tidak berubah")
	}
	os.WriteFile(testenv.AppOf(o).SiteFile("api"), []byte(old), 0o644)
	if s := siteSettings(t, o, "api"); s.Kind != "template" {
		t.Fatalf("%+v", s)
	}
}

// Situs Apache: formulir tidak mewakilinya (dokumentasi: belum tersedia). Dulu formulirnya tampil sebagai "PHP" dan setiap simpan ditolak.
func TestApacheSiteIsReadableButNotOfferedAForm(t *testing.T) {
	for _, kind := range []string{"apache", "apache-php"} {
		t.Run(kind, func(t *testing.T) {
			o := testenv.NewSiteEnv(t)
			putSite(t, o, o.Home, kind)
			if s := siteSettings(t, o, "toko"); s.Kind != "kustom" || s.Model != nil {
				t.Errorf("%+v", s)
			}
			a := testenv.AppOf(o)
			row := func() string {
				_, b := o.GetJSON("/api/sites")
				i := strings.Index(b, `"name":"toko"`)
				return b[i : i+strings.Index(b[i:], "}")]
			}
			active := row()
			if !strings.Contains(active, `"mode":"apache"`) || !strings.Contains(active, "Developer/proj") || strings.Contains(active, `"php":"8.4"`) != (kind == "apache-php") {
				t.Errorf("daftar: %s", active)
			}
			os.WriteFile(filepath.Join(o.Home, "Developer/proj/.env"), []byte("A=1\n"), 0o600)
			o.Stepup()
			if c, b := o.GetJSON("/api/sites/toko/env"); c != 200 || !strings.Contains(b, `"A=1\n"`) {
				t.Errorf(".env situs Apache: %d %s", c, b)
			}
			os.Rename(a.SiteFile("toko"), a.SiteFile("toko")+".disabled")
			paused := strings.Split(row(), `"enabled"`)[0]
			if paused != strings.Split(active, `"enabled"`)[0] {
				t.Errorf("situs yang dijeda harus tampil sama:\n%s\n%s", active, paused)
			}
		})
	}
}

func TestSitesOnFuturePHPSeriesAreRecognised(t *testing.T) {
	for _, v := range []string{"8.10", "9.0"} {
		o := testenv.NewSiteEnv(t)
		putSite(t, o, o.Home, "php")
		a := testenv.AppOf(o)
		os.WriteFile(a.SiteFile("toko"), []byte(strings.ReplaceAll(o.SiteConf("toko"), "dev-8.4", "dev-"+v)), 0o644)
		if s := siteSettings(t, o, "toko"); s.Model == nil || s.Model.Mode != "php" || s.Model.PHP != v {
			t.Errorf("PHP %s: %+v", v, s)
		}
	}
}

// Kata sandi dasar yang dinyalakan lewat editor config juga berlaku: dulu panel menampilkannya "mati" dan mengizinkan pengguna terakhirnya dihapus,
// sehingga tidak ada lagi yang bisa masuk.
func TestBasicAuthFromTheConfigEditorIsRecognised(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	putSite(t, o, o.Home, "statis")
	a := testenv.AppOf(o)
	o.Stepup()
	if c, b := o.Post("/api/sites/toko/auth/users", `{"user":"tim","password":"kata-sandi-1"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	for arg, want := range map[string]bool{`"Restricted"`: true, "Restricted": true, "off": false, `"off"`: false} {
		os.WriteFile(a.SiteFile("toko"), []byte(strings.Replace(o.SiteConf("toko"), "    location / {", "    auth_basic "+arg+";\n    location / {", 1)), 0o644)
		if _, b := o.GetJSON("/api/sites/toko/auth"); strings.Contains(b, `"enabled":true`) != want {
			t.Errorf("auth_basic %s: %s", arg, b)
		}
		if want {
			if c, _ := o.Post("/api/sites/toko/auth/users/tim/remove", `{}`); c != 400 {
				t.Errorf("pengguna terakhir terhapus selagi kata sandi menyala: %d", c)
			}
		}
		putSite(t, o, o.Home, "statis")
	}
}

func TestCertificateNoteNamesTheSuffixInUse(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	o.App.TLD = "test"
	testenv.WriteCert(t, o.App.CertDir, "demo.test", time.Now().Add(48*time.Hour))
	if _, b := o.GetJSON("/api/sites/demo/ssl"); strings.Contains(b, ".lab") || !strings.Contains(b, "domain .test") {
		t.Error(b)
	}
}

// Situs `addsite.sh --wildcard` (multi-tenant) dulu tidak bisa diedit sama sekali: kebijakan menolak *.toko.lab yang ditulis perintah itu sendiri.
func TestWildcardSiteCanBeEdited(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	o.Stepup()
	putSite(t, o, o.Home, "php")
	a := testenv.AppOf(o)
	wild := strings.ReplaceAll(o.SiteConf("toko"), "server_name toko.lab;", "server_name toko.lab *.toko.lab;")
	os.WriteFile(a.SiteFile("toko"), []byte(wild), 0o644)
	if c, b := o.RawEdit("toko", wild+"# catatan\n"); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	for _, bad := range []string{"*.lab", "*.lain.lab", "*.a.toko.lab", "*toko.lab"} {
		if c, _ := o.RawEdit("toko", strings.ReplaceAll(wild, "*.toko.lab", bad)); c != 400 {
			t.Errorf("%s: %d", bad, c)
		}
	}
}
