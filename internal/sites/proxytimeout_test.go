package sites

import (
	"os"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// nginx menolak direktif skalar yang muncul dua kali di satu blok, termasuk yang datang dari include. Situs proxy yang disimpan lewat panel
// memuat proxy.conf (proxy_read_timeout 300s) DAN batas waktunya sendiri, jadi `nginx -t` selalu gagal dan pengaturannya tidak pernah tersimpan.
func TestProxySiteHasNoDuplicateDirective(t *testing.T) {
	a := &core.App{NginxDir: "/mp/server/nginx", CertDir: "/certs", LogDir: "/logs", TLD: "lab", Wwwroot: t.TempDir(), SitesDir: t.TempDir()}
	conf, err := Generate(a, "api", Model{Mode: "proxy", Target: "3000", MaxBody: 10, ReadTimeout: 45, ForceHTTPS: true})
	if err != nil {
		t.Fatal(err)
	}
	if err := CheckConf(a, "api", conf); err != nil {
		t.Fatalf("aturan editor menolak hasil panel sendiri: %v", err)
	}
	snip, err := os.ReadFile("../../nginx/snippets/proxy.conf")
	if err != nil {
		t.Fatal(err)
	}
	inc, err := parseNginx(string(snip))
	if err != nil {
		t.Fatal(err)
	}
	top, err := parseNginx(conf)
	if err != nil {
		t.Fatal(err)
	}
	checked := 0
	for _, s := range top {
		for _, loc := range s.Block {
			if loc.Name != "location" || loc.Args[0] != "/" {
				continue
			}
			checked++
			seen, headers := map[string]string{}, 0
			for _, d := range loc.Block {
				ds := []*Dir{d}
				if d.Name == "include" {
					ds = inc
				}
				for _, d := range ds {
					if d.Name == "proxy_set_header" {
						headers++
						continue
					}
					if _, dup := seen[d.Name]; dup {
						t.Errorf("direktif ganda di location /: %s", d.Name)
					}
					seen[d.Name] = strings.Join(d.Args, " ")
				}
			}
			if seen["proxy_read_timeout"] != "45s" || seen["proxy_buffering"] != "off" || seen["proxy_http_version"] != "1.1" || headers != 6 {
				t.Errorf("pengaturan proxy tidak lengkap: %v, %d header", seen, headers)
			}
		}
	}
	if checked != 1 {
		t.Fatalf("location / diperiksa %d kali", checked)
	}
}
