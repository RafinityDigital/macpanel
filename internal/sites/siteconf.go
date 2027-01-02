package sites

import (
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

type Rewrite struct {
	From string `json:"from"`
	To   string `json:"to"`
	Flag string `json:"flag"`
}

type Model struct {
	Mode        string    `json:"mode"`   // php | proxy | statis
	Target      string    `json:"target"` // folder (php/statis) or port (proxy)
	PHP         string    `json:"php,omitempty"`
	Preset      string    `json:"preset,omitempty"` // php: laravel|wordpress; statis: static|spa
	Rewrites    []Rewrite `json:"rewrites"`
	MaxBody     int       `json:"max_body_mb"`
	ReadTimeout int       `json:"read_timeout_s"`
	ForceHTTPS  bool      `json:"force_https"`
	Gzip        bool      `json:"gzip"`
	Aliases     []string  `json:"aliases,omitempty"`
	PublicAck   bool      `json:"public_ack,omitempty"` // confirmation: a non-.lab name makes public exposure possible
	Auth        bool      `json:"auth,omitempty"`
	AllowIPs    []string  `json:"allow_ips,omitempty"`
}

const ModelHeader = "# panel-model: "

func validateModel(a *core.App, m *Model) error {
	switch m.Mode {
	case "php":
		if !core.ValidPHP(m.PHP) {
			return errors.New("versi PHP tidak valid (8.2 atau lebih baru)")
		}
		if m.Preset == "" {
			m.Preset = "laravel"
		}
		if m.Preset != "laravel" && m.Preset != "wordpress" {
			return errors.New("preset PHP: laravel atau wordpress")
		}
	case "statis":
		if m.Preset == "" {
			m.Preset = "static"
		}
		if m.Preset != "static" && m.Preset != "spa" {
			return errors.New("preset statis: static atau spa")
		}
		m.PHP = ""
	case "proxy":
		m.PHP, m.Preset = "", ""
	default:
		return errors.New("mode harus php, proxy, atau statis")
	}
	if m.Mode == "proxy" {
		if !core.NumRE.MatchString(m.Target) {
			return errors.New("target proxy harus port")
		}
	} else if core.NumRE.MatchString(m.Target) {
		return errors.New("target harus folder")
	}
	t, err := a.ValidTarget(m.Target)
	if err != nil {
		return err
	}
	m.Target = t
	if m.MaxBody < 1 || m.MaxBody > 1024 || m.ReadTimeout < 10 || m.ReadTimeout > 600 {
		return errors.New("max_body_mb 1-1024, read_timeout_s 10-600")
	}
	if err := validateExtras(a, m); err != nil {
		return err
	}
	if len(m.Rewrites) > 50 {
		return errors.New("maksimal 50 aturan rewrite")
	}
	if m.Rewrites == nil {
		m.Rewrites = []Rewrite{}
	}
	for _, r := range m.Rewrites {
		if !rewriteOK.MatchString(r.From) || len(r.From) > 200 || len(r.To) > 300 || !rewriteOK.MatchString(r.To) {
			return errors.New("aturan rewrite memuat karakter terlarang")
		}
		if !strings.HasPrefix(r.To, "/") && !strings.HasPrefix(r.To, "http://") && !strings.HasPrefix(r.To, "https://") {
			return errors.New("tujuan rewrite harus diawali / atau http(s)://")
		}
		if !externalURL(r.To) && leavesRoot(r.To) {
			return errors.New("aturan rewrite memuat karakter terlarang")
		}
		switch r.Flag {
		case "", "last", "break", "redirect", "permanent":
		default:
			return errors.New("flag rewrite: last, break, redirect, permanent")
		}
	}
	return nil
}

// proxyHeaders = nginx/snippets/proxy.conf without proxy_read_timeout (guarded by TestProxySiteHasNoDuplicateDirective).
const proxyHeaders = `        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_buffering off;
`

// Generate writes the config from the form model. Changing its output makes sites that are already saved read as "edited manually": readSite must still
// recognize the old output (see hiddenRule). An isolated site keeps the PHP in its own box; when it is not known whether it is isolated, there is no config.
func Generate(a *core.App, name string, m Model) (string, error) {
	boxed, err := isBoxed(a, name)
	if err != nil {
		return "", err
	}
	return generate(a, name, m, m.Mode != "proxy", boxed)
}

// generate: hiddenRule = refuse hidden files (/.env, /.git). Only for sites whose files nginx reads itself. On a proxy site the rule blocks valid addresses of
// the app: the Vite dev server serves its dependencies at /node_modules/.vite/deps/. An older panel also wrote it for proxy sites. boxed: with the PHP of an
// isolated site, and the line that keeps nginx inside its folder.
func generate(a *core.App, name string, m Model, hiddenRule, boxed bool) (string, error) {
	if err := validateModel(a, &m); err != nil {
		return "", err
	}
	host := name + "." + a.TLD
	if m.Auth && len(authUsers(a, name)) == 0 {
		return "", errors.New("tambahkan minimal satu pengguna sebelum mengaktifkan password dasar")
	}
	names := host
	if len(m.Aliases) > 0 {
		names += " " + strings.Join(m.Aliases, " ")
	}
	acl := ""
	if len(m.AllowIPs) > 0 {
		acl = "    allow 127.0.0.1;\n    allow ::1;\n"
		for _, ip := range m.AllowIPs {
			acl += "    allow " + ip + ";\n"
		}
		acl += "    deny all;\n"
	}
	links := ""
	if boxed {
		links = linksLine(a, name)
	}
	mj, _ := json.Marshal(m)
	var body strings.Builder
	fmt.Fprintf(&body, "    client_max_body_size %dm;\n", m.MaxBody)
	if m.Gzip {
		body.WriteString("    gzip on;\n    gzip_vary on;\n    gzip_min_length 1024;\n    gzip_types text/css application/javascript application/json image/svg+xml text/plain;\n")
	}
	fmt.Fprintf(&body, "    access_log %s/%s.log%s;\n", a.LogDir, name, logFormat(a))
	if m.Auth {
		fmt.Fprintf(&body, "    auth_basic \"Restricted\";\n    auth_basic_user_file %s;\n", AuthFile(a, name))
	}
	for _, r := range m.Rewrites {
		if r.Flag != "" {
			fmt.Fprintf(&body, "    rewrite %s %s %s;\n", r.From, r.To, r.Flag)
		} else {
			fmt.Fprintf(&body, "    rewrite %s %s;\n", r.From, r.To)
		}
	}
	if hiddenRule {
		body.WriteString("    location ~ /\\.(?!well-known) { return 404; }\n")
	}
	switch m.Mode {
	case "php":
		q := "$query_string"
		if m.Preset == "wordpress" {
			q = "$args"
		}
		fmt.Fprintf(&body, "    root %s;\n    index index.php index.html;\n    location / { try_files $uri $uri/ /index.php?%s; }\n", m.Target, q)
		loc := "^/index\\.php(/|$)"
		extra := ""
		if m.Preset == "wordpress" {
			loc, extra = "\\.php$", "        try_files $uri =404;\n"
		}
		fmt.Fprintf(&body, "    location ~ %s {\n%s        fastcgi_split_path_info ^(.+\\.php)(/.+)$;\n        fastcgi_pass unix:%s;\n        include /opt/homebrew/etc/nginx/fastcgi_params;\n        fastcgi_param SCRIPT_FILENAME $realpath_root$fastcgi_script_name;\n        fastcgi_param PATH_INFO $fastcgi_path_info;\n        fastcgi_param HTTPS on;\n        fastcgi_read_timeout %ds;\n    }\n", loc, extra, phpSocket(name, m.PHP, boxed), m.ReadTimeout)
		if m.Preset == "laravel" {
			body.WriteString("    location ~ \\.php$ { return 404; }\n")
		}
	case "statis":
		fb := "=404"
		if m.Preset == "spa" {
			fb = "/index.html"
		}
		fmt.Fprintf(&body, "    root %s;\n    index index.html;\n    location / { try_files $uri $uri/ %s; }\n", m.Target, fb)
	case "proxy":
		// The text of snippets/proxy.conf is written inline, not included: the snippet has its own proxy_read_timeout and nginx refuses duplicate directives.
		fmt.Fprintf(&body, "    location / {\n%s        proxy_pass http://127.0.0.1:%s;\n        proxy_read_timeout %ds;\n    }\n", proxyHeaders, m.Target, m.ReadTimeout)
	}
	var b strings.Builder
	b.WriteString(ModelHeader + string(mj) + "\n")
	fmt.Fprintf(&b, "server {\n%s    listen 80; listen [::]:80;\n    server_name %s;\n%s    include %s/snippets/tailnet_only.conf;\n", links, names, acl, a.NginxDir)
	if m.ForceHTTPS {
		b.WriteString("    return 301 https://$host$request_uri;\n}\n")
	} else {
		b.WriteString(body.String() + "}\n")
	}
	fmt.Fprintf(&b, "server {\n%s    listen 443 ssl; listen [::]:443 ssl;\n    http2 on;\n    server_name %s;\n%s    include %s/snippets/tailnet_only.conf;\n    ssl_certificate     %s/%s.pem;\n    ssl_certificate_key %s/%s-key.pem;\n", links, names, acl, a.NginxDir, a.CertDir, host, a.CertDir, host)
	b.WriteString(body.String() + "}\n")
	return b.String(), nil
}

type SiteState struct {
	Kind    string // template (made by the panel) | legacy (made by addsite.sh) | custom (edited manually) | kustom (outside the form, including Apache)
	Model   *Model // nil only for kustom
	Info    SiteInfo
	Content string
}

// authOn: whether the basic password is in effect in the current config, also when it was turned on in the config editor.
func (st *SiteState) authOn() bool {
	for _, m := range authBasicRE.FindAllStringSubmatch(st.Content, -1) {
		if strings.Trim(m[1], "\"' ") != "off" {
			return true
		}
	}
	return false
}

var authBasicRE = regexp.MustCompile(`(?m)^\s*auth_basic\s+([^;]+);`)

// readSite also reads a paused site. What changes a site has been through SiteParam, which refuses a paused one, and applyConf looks once more.
func readSite(a *core.App, name string) (*SiteState, error) {
	conf, _ := a.SiteConf(name)
	b, err := os.ReadFile(conf)
	if err != nil {
		return nil, errors.New("situs tidak ada")
	}
	st := &SiteState{Content: string(b), Info: siteInfo(a, name, string(b))}
	first, _, _ := strings.Cut(st.Content, "\n")
	var saved *Model
	if strings.HasPrefix(first, ModelHeader) {
		var m Model
		d := json.NewDecoder(strings.NewReader(strings.TrimPrefix(first, ModelHeader)))
		d.DisallowUnknownFields()
		if d.Decode(&m) == nil {
			plain := unboxed(a, name, st.Content)
			for _, hidden := range []bool{true, false} {
				if g, err := generate(a, name, m, hidden, false); err == nil && unboxed(a, name, g) == plain {
					st.Kind, st.Model = "template", &m
					return st, nil
				}
			}
			saved = &m
		}
	}
	if st.Info.Mode == "kustom" || st.Info.Mode == "apache" {
		st.Kind = "kustom"
		return st, nil
	}
	m, exact := legacyModel(a, st.Info, st.Content)
	st.Kind = "legacy"
	if strings.HasPrefix(first, ModelHeader) || (!exact && !st.Info.System) {
		st.Kind = "custom"
	}
	if saved != nil && saved.Mode == m.Mode { // the saved one has more (rewrite, IP limits, gzip); type, folder and PHP version come from the one in effect
		saved.Target, saved.PHP = m.Target, m.PHP
		m = *saved
	}
	st.Model = &m
	return st, nil
}

func atomicWrite(path, content string) error {
	tmp := filepath.Join(filepath.Dir(path), "."+filepath.Base(path)+".tmp") // does not end in .conf: nginx does not include it
	if err := os.WriteFile(tmp, []byte(content), 0o644); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// applyConf: back up the old version -> write atomically -> nginx -t -> reload; a failure anywhere = the old config is restored.
// seen = the content the change is based on. When the file is already different after waiting for its turn (site paused or removed, domain suffix changed),
// nothing is written, because writing would undo that change: the client gets a 409 and the result is false. Every config that the panel writes goes through here,
// so this is also where an operator is held to the folder and port of the site, whatever the handler looked at before.
func applyConf(a *core.App, w http.ResponseWriter, ss *store.Session, name, seen, content, note string) (core.Result, bool) {
	if !a.LockOr409(w) {
		return core.Result{}, false
	}
	defer a.Mu.Unlock()
	boxed, err := isBoxed(a, name)
	if err != nil {
		core.WriteError(w, 409, err.Error())
		return core.Result{}, false
	}
	was, now := siteInfo(a, name, seen), siteInfo(a, name, content)
	if boxed && !sameBox(a, was, now) {
		core.WriteError(w, 409, "situs ini terisolasi. Matikan dulu isolasinya untuk mengganti jenis, folder, atau port")
		return core.Result{}, false
	}
	path := a.SiteFile(name)
	if old, err := os.ReadFile(path); err != nil || string(old) != seen {
		core.WriteError(w, 409, "config berubah sejak dibuka; muat ulang")
		return core.Result{}, false
	}
	if !operatorConfOK(a, w, ss, name, seen, content) {
		return core.Result{}, false
	}
	a.Store.AddVersion(name, ss.User, seen, "sebelum: "+note, a.Now())
	_ = os.MkdirAll(a.LogDir, 0o755)
	if err := atomicWrite(path, content); err != nil {
		return core.Result{Code: 1, Out: "gagal menulis config: " + err.Error()}, true
	}
	// The PHP in the box is of the version that the config names. It may not be there at all when isolating the site was cut short.
	restart := func() core.Result {
		if !boxed || now.PHP == "" || was.PHP == now.PHP && usesBox(name, seen) == usesBox(name, content) {
			return core.Result{}
		}
		return a.RunLab([]string{"isolate", "_php", name}, "")
	}
	restarted := false
	revert := func() {
		_ = atomicWrite(path, seen)
		if restarted {
			restart()
		}
	}
	if t := a.RunLab([]string{"nginx", "test"}, ""); t.Code != 0 {
		revert()
		return core.Result{Code: 1, Out: "nginx -t gagal, config lama dipulihkan:\n" + t.Out}, true
	}
	restarted = true
	if r := restart(); r.Code != 0 {
		revert()
		return core.Result{Code: 1, Out: errBoxPHP.Error() + "\n" + r.Out}, true
	}
	if r := a.RunLab([]string{"nginx", "reload"}, ""); r.Code != 0 {
		revert()
		a.RunLab([]string{"nginx", "reload"}, "")
		return core.Result{Code: 1, Out: "reload gagal, config lama dipulihkan:\n" + r.Out}, true
	}
	a.Store.AddVersion(name, ss.User, content, note, a.Now())
	return core.Result{Out: "OK: config diterapkan, nginx reload berhasil"}, true
}
