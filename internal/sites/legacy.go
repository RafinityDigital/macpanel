package sites

import (
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// Situs dari `lab site add` belum memuat baris panel-model. Nilai formulirnya dibaca dari config yang berlaku, bukan ditebak: dulu situs WordPress tampil
// sebagai "laravel" dan proxy sebagai 10 MB / 120 detik, jadi simpan pertama diam-diam mematikan wp-admin atau memangkas batas yang berlaku.

var confMB = regexp.MustCompile(`(?m)^\s*client_max_body_size\s+(\d+)[mM];`)

var confTimeout = regexp.MustCompile(`(?m)^\s*(?:proxy|fastcgi)_read_timeout\s+(\d+)s?;`)

// confNumber: angka pertama yang cocok di teks-teks config (yang paling khusus lebih dulu), dibatasi ke rentang yang diterima formulir.
func confNumber(re *regexp.Regexp, def, lo, hi int, texts ...string) int {
	n := def
	for _, t := range texts {
		if m := re.FindStringSubmatch(t); m != nil {
			n, _ = strconv.Atoi(m[1])
			break
		}
	}
	return min(max(n, lo), hi)
}

func readText(path string) string {
	b, _ := os.ReadFile(path)
	return string(b)
}

// legacyModel menurunkan model formulir dari config tanpa baris panel-model. exact salah bila config memuat sesuatu yang tidak bisa diwakili formulir
// (location, rewrite, header, wildcard, ...): menyimpannya akan membuang isi itu, jadi butuh persetujuan seperti config yang diedit manual.
func legacyModel(a *core.App, s SiteInfo, src string) (m Model, exact bool) {
	m = Model{Mode: s.Mode, Target: s.Target, PHP: s.PHP, Rewrites: []Rewrite{}}
	m.MaxBody = confNumber(confMB, 100, 1, 1024, src, readText(filepath.Join(a.NginxDir, "nginx.conf")))
	snippet := ""
	if s.Mode == "proxy" {
		snippet = readText(filepath.Join(a.NginxDir, "snippets", "proxy.conf"))
	}
	def := 120
	if s.Mode == "proxy" {
		def = 300
	}
	m.ReadTimeout = confNumber(confTimeout, def, 10, 600, src, snippet)
	switch s.Mode {
	case "php":
		m.Preset = "laravel"
	case "statis":
		m.Preset = "static"
	}
	top, err := parseNginx(src)
	if err != nil {
		m.ForceHTTPS = true
		return m, false
	}
	exact = len(top) <= 2
	m.ForceHTTPS = len(top) < 2
	for _, srv := range top {
		for _, d := range srv.Block {
			if !legacyDirective(a, s, &m, d) {
				exact = false
			}
		}
	}
	return m, exact
}

// legacyDirective memeriksa satu direktif tingkat server; benar bila formulir bisa mewakilinya. Nilai yang ditemukan ditulis ke m.
func legacyDirective(a *core.App, s SiteInfo, m *Model, d *Dir) bool {
	arg := strings.Join(d.Args, " ")
	switch d.Name {
	case "listen", "http2", "ssl_certificate", "ssl_certificate_key", "client_max_body_size", "fastcgi_pass":
		return true
	case "root", "index":
		return true
	case "include":
		return arg == a.NginxDir+"/snippets/tailnet_only.conf"
	case "access_log":
		return arg == a.LogDir+"/"+s.Name+".log"
	case "return":
		if arg == "301 https://$host$request_uri" {
			m.ForceHTTPS = true
			return true
		}
		return false
	case "server_name":
		ok := true
		for _, n := range d.Args {
			switch {
			case n == s.Host || slices.Contains(m.Aliases, n):
			case aliasValid(a, n) && len(m.Aliases) < 10:
				m.Aliases = append(m.Aliases, n)
			default:
				ok = false // wildcard atau nama yang tidak diterima formulir
			}
		}
		return ok
	case "location":
		return legacyLocation(a, m, d, arg)
	}
	return false
}

func legacyLocation(a *core.App, m *Model, d *Dir, arg string) bool {
	inner := map[string]string{}
	for _, c := range d.Block {
		if c.Open {
			return false
		}
		k := c.Name
		if k == "fastcgi_param" && len(c.Args) > 0 {
			k += " " + c.Args[0]
		}
		inner[k] = strings.Join(c.Args, " ")
	}
	only := func(allowed ...string) bool {
		for k := range inner {
			if !slices.Contains(allowed, k) {
				return false
			}
		}
		return true
	}
	switch arg {
	case `~ /\.(?!well-known)`:
		return only("return")
	case "/":
		switch try := inner["try_files"]; {
		case m.Mode == "statis" && try == "$uri $uri/ /index.html":
			m.Preset = "spa"
		case try != "" && try != "$uri $uri/ =404" && try != "$uri =404" && !strings.HasPrefix(try, "$uri $uri/ /index.php?"):
			return false
		}
		if inc := inner["include"]; inc != "" && inc != a.NginxDir+"/snippets/proxy.conf" {
			return false
		}
		if p := proxyPassOK.FindStringSubmatch(inner["proxy_pass"]); inner["proxy_pass"] != "" && (p == nil || p[2] != "") {
			return false // proxy ke subjalur: formulir hanya mengenal port
		}
		return only("try_files", "include", "proxy_pass", "proxy_read_timeout")
	case `~ ^/index\.php(/|$)`, `~ \.php$`:
		if only("return") {
			return inner["return"] == "404"
		}
		if arg == `~ \.php$` {
			m.Preset = "wordpress" // semua berkas .php dijalankan, bukan hanya index.php
		}
		return only("try_files", "fastcgi_split_path_info", "fastcgi_pass", "include", "fastcgi_param SCRIPT_FILENAME", "fastcgi_param PATH_INFO", "fastcgi_param HTTPS", "fastcgi_read_timeout")
	}
	return false
}
