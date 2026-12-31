package sites

import (
	"errors"
	"fmt"
	"regexp"
	"strings"
	"unicode/utf8"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// Dir is one nginx directive (with a block when Open).
type Dir struct {
	Name  string
	Args  []string
	Block []*Dir
	Open  bool
	Line  int
}

const (
	maxConfSize = 64 << 10
	maxDepth    = 4
)

func isDelim(r rune) bool {
	return r == ' ' || r == '\t' || r == '\r' || r == '\n' || r == ';' || r == '{' || r == '}'
}

// parseNginx is a strict parser that mirrors the token rules of nginx (quotes ' and ", a backslash quotes the next character, a comment only at the start of a
// token). Anything unclear is rejected (fail-closed).
func parseNginx(src string) ([]*Dir, error) {
	if len(src) > maxConfSize {
		return nil, errors.New("config terlalu besar (maks 64 KB)")
	}
	if !utf8.ValidString(src) || strings.ContainsRune(src, 0) {
		return nil, errors.New("karakter tidak valid")
	}
	if strings.Contains(src, "${") {
		return nil, errors.New("${...} tidak diizinkan")
	}
	rs := []rune(src)
	var top []*Dir
	var stack []*Dir
	var toks []string
	line, tokLine := 1, 1
	add := func(d *Dir) {
		if len(stack) == 0 {
			top = append(top, d)
		} else {
			p := stack[len(stack)-1]
			p.Block = append(p.Block, d)
		}
	}
	fail := func(m string) ([]*Dir, error) { return nil, fmt.Errorf("baris %d: %s", line, m) }
	for i := 0; i < len(rs); {
		c := rs[i]
		switch {
		case c == '\n':
			line++
			i++
		case c == ' ' || c == '\t' || c == '\r':
			i++
		case c == '#':
			for i < len(rs) && rs[i] != '\n' {
				i++
			}
		case c == ';':
			if len(toks) == 0 {
				return fail("';' tak terduga")
			}
			add(&Dir{Name: toks[0], Args: toks[1:], Line: tokLine})
			toks = nil
			i++
		case c == '{':
			if len(toks) == 0 {
				return fail("'{' tak terduga")
			}
			d := &Dir{Name: toks[0], Args: toks[1:], Open: true, Line: tokLine}
			add(d)
			stack = append(stack, d)
			if len(stack) > maxDepth {
				return fail("blok terlalu dalam")
			}
			toks = nil
			i++
		case c == '}':
			if len(toks) != 0 || len(stack) == 0 {
				return fail("'}' tak terduga")
			}
			stack = stack[:len(stack)-1]
			i++
		default:
			if len(toks) == 0 {
				tokLine = line
			}
			var sb strings.Builder
			if c == '"' || c == '\'' {
				q := c
				i++
				for {
					if i >= len(rs) {
						return fail("tanda kutip tidak ditutup")
					}
					ch := rs[i]
					if ch == '\\' {
						if i+1 >= len(rs) {
							return fail("backslash di akhir")
						}
						n := rs[i+1]
						if n != '"' && n != '\'' && n != '\\' {
							sb.WriteRune('\\')
						}
						sb.WriteRune(n)
						i += 2
						continue
					}
					if ch == q {
						i++
						break
					}
					if ch == '\n' {
						line++
					}
					sb.WriteRune(ch)
					i++
				}
				if i < len(rs) && !isDelim(rs[i]) {
					return fail("karakter tepat setelah tanda kutip")
				}
			} else {
				for i < len(rs) {
					ch := rs[i]
					if ch == '\\' {
						if i+1 >= len(rs) {
							return fail("backslash di akhir")
						}
						sb.WriteRune(ch)
						sb.WriteRune(rs[i+1])
						i += 2
						continue
					}
					if isDelim(ch) {
						break
					}
					sb.WriteRune(ch)
					i++
				}
			}
			toks = append(toks, sb.String())
		}
	}
	if len(toks) != 0 || len(stack) != 0 {
		return fail("config tidak lengkap (kurang ';' atau '}')")
	}
	return top, nil
}

// phpSockOK: the PHP that all sites share, or the one in the box of an isolated site (its name).
var phpSockOK = regexp.MustCompile(`^unix:/opt/homebrew/var/run/(?:macpanel-site/([a-z0-9-]+)/)?php-fpm-dev-[0-9]\.[0-9]{1,2}\.sock$`)

var proxyPassOK = regexp.MustCompile(`^http://127\.0\.0\.1:([0-9]{1,5})(/[A-Za-z0-9._~/%-]*)?$`)

var rewriteOK = regexp.MustCompile(`^[A-Za-z0-9_\-./^$()*+?|\[\]:%=&~,@!]+$`)

var uriVar = regexp.MustCompile(`\$([A-Za-z0-9_]+)`)

// The value is already normalized by nginx or cannot contain a "/" from the visitor.
var uriVarOK = regexp.MustCompile(`^(uri|document_uri|host|server_name|scheme|[1-9])$`)

// leavesRoot: nginx appends this value to root as it is. ".." or a variable whose content is sent by the visitor ($arg_x, $http_x) makes it serve any file that
// belongs to this account, so checking `root` alone is not enough. The part after "?" is only the query string.
func leavesRoot(x string) bool {
	x, _, _ = strings.Cut(strings.ReplaceAll(x, "$is_args", "?"), "?")
	for _, seg := range strings.Split(x, "/") {
		if seg == ".." {
			return true
		}
	}
	for _, m := range uriVar.FindAllStringSubmatch(x, -1) {
		if !uriVarOK.MatchString(m[1]) {
			return true
		}
	}
	return false
}

func externalURL(x string) bool {
	return strings.HasPrefix(x, "http://") || strings.HasPrefix(x, "https://") || strings.HasPrefix(x, "$scheme")
}

type policy struct {
	a     *core.App
	name  string
	host  string
	boxed bool // the site is isolated
}

// directives that are ALLOWED. Anything else is rejected (include, load_module, if, set, map, upstream, perl/lua/js, allow, deny, alias, error_log, etc).
var allowedDirs = map[string]bool{
	"server": true, "listen": true, "server_name": true, "http2": true, "include": true, "ssl_certificate": true, "ssl_certificate_key": true,
	"location": true, "root": true, "index": true, "return": true, "rewrite": true, "try_files": true, "client_max_body_size": true,
	"add_header": true, "access_log": true, "gzip": true, "gzip_types": true, "gzip_min_length": true, "gzip_vary": true, "charset": true,
	"error_page": true, "expires": true, "etag": true, "proxy_pass": true, "proxy_http_version": true, "proxy_set_header": true,
	"proxy_read_timeout": true, "proxy_send_timeout": true, "proxy_connect_timeout": true, "proxy_buffering": true,
	"fastcgi_pass": true, "fastcgi_param": true, "fastcgi_split_path_info": true, "fastcgi_read_timeout": true,
	"fastcgi_send_timeout": true, "fastcgi_buffers": true, "fastcgi_buffer_size": true, "fastcgi_busy_buffers_size": true,
	"fastcgi_intercept_errors": true, "sendfile": true, "keepalive_timeout": true,
	"allow": true, "deny": true, "auth_basic": true, "auth_basic_user_file": true,
}

var serverOnly = map[string]bool{"listen": true, "server_name": true, "http2": true, "ssl_certificate": true, "ssl_certificate_key": true}

func CheckConf(a *core.App, name, src string) error {
	top, err := parseNginx(src)
	if err != nil {
		return err
	}
	boxed, err := isBoxed(a, name)
	if err != nil {
		return err
	}
	p := &policy{a: a, name: name, host: name + "." + a.TLD, boxed: boxed}
	if len(top) == 0 || len(top) > 3 {
		return errors.New("harus berisi 1-3 blok server")
	}
	for _, d := range top {
		if d.Name != "server" || !d.Open || len(d.Args) != 0 {
			return fmt.Errorf("baris %d: hanya blok 'server { }' yang boleh di tingkat atas", d.Line)
		}
		if err := p.server(d); err != nil {
			return err
		}
	}
	return nil
}

func (p *policy) server(s *Dir) error {
	hasGuard, hasName, hasListen, hasLinks := false, false, false, false
	for _, d := range s.Block {
		if d.Name == "error_page" && hasGuard { // nginx uses the first one for a code, and the snippet brings the pages of the panel
			return bad(d, "tulis sebelum include tailnet_only.conf, supaya halaman Anda yang dipakai")
		}
		if d.Name == "include" && len(d.Args) == 1 && d.Args[0] == p.a.NginxDir+"/snippets/tailnet_only.conf" && !d.Open {
			hasGuard = true
		}
		if d.Name == "include" && len(d.Args) == 1 && d.Args[0] == linksFile(p.a, p.name) && !d.Open {
			hasLinks = true
		}
		if d.Name == "server_name" {
			hasName = true
		}
		if d.Name == "listen" {
			hasListen = true
		}
	}
	if !hasGuard {
		return fmt.Errorf("baris %d: setiap blok server wajib 'include %s/snippets/tailnet_only.conf;' (pembatas Tailscale)", s.Line, p.a.NginxDir)
	}
	if p.boxed && !hasLinks { // without it nginx reads for visitors what the site itself may not read
		return fmt.Errorf("baris %d: setiap blok server situs terisolasi wajib 'include %s;'", s.Line, linksFile(p.a, p.name))
	}
	if !hasName || !hasListen {
		return fmt.Errorf("baris %d: server wajib punya listen dan server_name", s.Line)
	}
	return p.block(s.Block, true)
}

var errorPageLine = regexp.MustCompile(`^\s*error_page\s[^;{}#]*;\s*(?:#.*)?$`)

// errorPagesFirst puts the `error_page` lines of a site in front of its access list, where they have to be since 1.6: a version that was saved before has them
// behind it. Only lines that hold nothing else; CheckConf judges the result. The same as own_first in cli/labcli/waf.py.
func errorPagesFirst(a *core.App, src string) string {
	top, err := parseNginx(src)
	if err != nil {
		return src
	}
	lines, before, moved := strings.SplitAfter(src, "\n"), map[int]string{}, map[int]bool{}
	for _, s := range top {
		guard := 0
		for _, d := range s.Block {
			switch {
			case guard == 0 && d.Name == "include" && len(d.Args) == 1 && d.Args[0] == a.NginxDir+"/snippets/tailnet_only.conf":
				guard = d.Line
			case guard > 0 && d.Name == "error_page" && d.Line > guard && !moved[d.Line] && errorPageLine.MatchString(strings.TrimRight(lines[d.Line-1], "\r\n")):
				before[guard] += lines[d.Line-1]
				moved[d.Line] = true
			}
		}
	}
	var out strings.Builder
	for i, ln := range lines {
		out.WriteString(before[i+1])
		if !moved[i+1] {
			out.WriteString(ln)
		}
	}
	return out.String()
}

func (p *policy) block(ds []*Dir, inServer bool) error {
	// A block with allow/deny must end with 'deny all'; otherwise a location block can open access from outside the tailnet.
	var lastACL *Dir
	for _, d := range ds {
		if d.Name == "allow" || d.Name == "deny" {
			lastACL = d
		}
	}
	if lastACL != nil && !(lastACL.Name == "deny" && len(lastACL.Args) == 1 && lastACL.Args[0] == "all") {
		return bad(lastACL, "daftar allow/deny harus diakhiri 'deny all'")
	}
	for _, d := range ds {
		if !allowedDirs[d.Name] {
			return fmt.Errorf("baris %d: direktif '%s' tidak diizinkan", d.Line, d.Name)
		}
		if serverOnly[d.Name] && !inServer {
			return fmt.Errorf("baris %d: '%s' hanya boleh di tingkat server", d.Line, d.Name)
		}
		if d.Open && d.Name != "location" {
			return fmt.Errorf("baris %d: '%s' tidak boleh punya blok", d.Line, d.Name)
		}
		if !d.Open && d.Name == "location" {
			return fmt.Errorf("baris %d: location butuh blok", d.Line)
		}
		for _, x := range d.Args {
			if len(x) > 500 {
				return fmt.Errorf("baris %d: argumen terlalu panjang", d.Line)
			}
		}
		if err := p.one(d); err != nil {
			return err
		}
		if d.Open {
			if err := p.block(d.Block, false); err != nil {
				return err
			}
		}
	}
	return nil
}

func bad(d *Dir, m string) error { return fmt.Errorf("baris %d: %s: %s", d.Line, d.Name, m) }

func (p *policy) one(d *Dir) error {
	a := p.a
	switch d.Name {
	case "listen":
		j := strings.Join(d.Args, " ")
		if j != "80" && j != "[::]:80" && j != "443 ssl" && j != "[::]:443 ssl" {
			return bad(d, "hanya 80, [::]:80, 443 ssl, [::]:443 ssl")
		}
	case "server_name":
		if len(d.Args) < 1 || len(d.Args) > 11 || d.Args[0] != p.host {
			return bad(d, "nama pertama harus tepat "+p.host+" (maks 10 domain tambahan)")
		}
		for _, al := range d.Args[1:] {
			if al == "*."+p.host { // addsite.sh --wildcard: a subdomain of this site itself
				continue
			}
			if !aliasValid(a, al) {
				return bad(d, "domain tambahan harus berbentuk nama."+a.TLD+" atau nama host umum")
			}
			if al == p.host || aliasConflict(a, p.name, al) {
				return bad(d, "domain "+al+" sudah dipakai situs lain")
			}
		}
	case "allow":
		if len(d.Args) != 1 || !inTailnet(d.Args[0]) {
			return bad(d, "hanya IP/CIDR di dalam Tailscale atau loopback (aturan hanya boleh mempersempit)")
		}
	case "deny":
		if len(d.Args) != 1 || d.Args[0] != "all" {
			return bad(d, "hanya 'deny all'")
		}
	case "auth_basic":
		if len(d.Args) != 1 || strings.ContainsAny(d.Args[0], "$") || len(d.Args[0]) > 60 {
			return bad(d, "satu string tanpa variabel, atau off")
		}
	case "auth_basic_user_file":
		if len(d.Args) != 1 || d.Args[0] != AuthFile(a, p.name) {
			return bad(d, "harus berkas htpasswd milik situs ini")
		}
	case "include":
		ok := len(d.Args) == 1 && (d.Args[0] == a.NginxDir+"/snippets/tailnet_only.conf" || d.Args[0] == a.NginxDir+"/snippets/proxy.conf" || d.Args[0] == "/opt/homebrew/etc/nginx/fastcgi_params" || d.Args[0] == linksFile(a, p.name))
		if !ok {
			return bad(d, "hanya snippet tailnet_only.conf, proxy.conf, atau fastcgi_params")
		}
	case "ssl_certificate":
		if len(d.Args) != 1 || d.Args[0] != a.CertDir+"/"+p.host+".pem" {
			return bad(d, "path sertifikat harus milik situs ini")
		}
	case "ssl_certificate_key":
		if len(d.Args) != 1 || d.Args[0] != a.CertDir+"/"+p.host+"-key.pem" {
			return bad(d, "path kunci harus milik situs ini")
		}
	case "root":
		if len(d.Args) != 1 || strings.Contains(d.Args[0], "$") || leavesRoot(d.Args[0]) {
			return bad(d, "satu path tetap tanpa variabel")
		}
		if _, err := a.UnderDev(d.Args[0]); err != nil {
			return bad(d, err.Error())
		}
	case "try_files", "index", "error_page":
		for _, x := range d.Args {
			if !externalURL(x) && leavesRoot(x) {
				return bad(d, "alamat harus tetap di dalam root (tanpa '..'; variabel hanya $uri atau $1-$9)")
			}
		}
	case "proxy_pass":
		if len(d.Args) != 1 {
			return bad(d, "satu argumen")
		}
		m := proxyPassOK.FindStringSubmatch(d.Args[0])
		if m == nil {
			return bad(d, "hanya http://127.0.0.1:PORT[/path]")
		}
		if _, err := a.ValidTarget(m[1]); err != nil {
			return bad(d, err.Error())
		}
	case "fastcgi_pass":
		if len(d.Args) != 1 {
			return bad(d, "hanya socket php-fpm-dev-<versi>.sock")
		}
		m := phpSockOK.FindStringSubmatch(d.Args[0])
		if m == nil || m[1] != "" && m[1] != p.name {
			return bad(d, "hanya socket php-fpm-dev-<versi>.sock")
		}
		if p.boxed && m[1] == "" { // the shared PHP runs outside the box
			return bad(d, "situs ini terisolasi, jadi harus memakai socket di macpanel-site/"+p.name)
		}
	case "fastcgi_param":
		if len(d.Args) < 2 || len(d.Args) > 3 {
			return bad(d, "format: nama nilai")
		}
		n := d.Args[0]
		if n == "PHP_VALUE" || n == "PHP_ADMIN_VALUE" || (n == "HTTP_PROXY" && d.Args[1] != "") {
			return bad(d, "parameter "+n+" dilarang")
		}
		if n == "SCRIPT_FILENAME" && d.Args[1] != "$realpath_root$fastcgi_script_name" && d.Args[1] != "$document_root$fastcgi_script_name" {
			return bad(d, "SCRIPT_FILENAME harus $realpath_root$fastcgi_script_name")
		}
		if n == "PATH_TRANSLATED" && d.Args[1] != "$realpath_root$fastcgi_path_info" && d.Args[1] != "$document_root$fastcgi_path_info" {
			return bad(d, "parameter "+n+" dilarang") // PHP-FPM runs this file when SCRIPT_FILENAME is missing
		}
	case "access_log":
		own := len(d.Args) > 0 && d.Args[0] == a.LogDir+"/"+p.name+".log"
		if off := len(d.Args) == 1 && d.Args[0] == "off"; !off && !(own && (len(d.Args) == 1 || len(d.Args) == 2 && d.Args[1] == siteLog)) {
			return bad(d, "hanya 'off' atau log situs ini")
		}
	case "location":
		if len(d.Args) < 1 || len(d.Args) > 2 {
			return bad(d, "argumen location tidak valid")
		}
		if len(d.Args) == 2 {
			switch d.Args[0] {
			case "~", "~*", "=", "^~":
			default:
				return bad(d, "modifier tidak valid")
			}
		}
		if len(d.Args[len(d.Args)-1]) > 200 {
			return bad(d, "pola terlalu panjang")
		}
	case "rewrite":
		if len(d.Args) < 2 || len(d.Args) > 3 {
			return bad(d, "format: regex pengganti [flag]")
		}
		if len(d.Args) == 3 {
			switch d.Args[2] {
			case "last", "break", "redirect", "permanent":
			default:
				return bad(d, "flag tidak valid")
			}
		}
		if !externalURL(d.Args[1]) && leavesRoot(d.Args[1]) {
			return bad(d, "alamat harus tetap di dalam root (tanpa '..'; variabel hanya $uri atau $1-$9)")
		}
	case "return":
		if len(d.Args) < 1 || len(d.Args) > 2 {
			return bad(d, "argumen tidak valid")
		}
	}
	return nil
}
