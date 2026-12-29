// Package panelaccess: the devices that may open the panel (nginx allowlist for the panel site).
//
// Files touched: <NginxDir>/snippets/panel_devices.conf (the allow/deny list) and, only when turning it on, <SitesDir>/panel.conf (include tailnet_only.conf is
// replaced by include panel_devices.conf). Every change: dated backup -> atomic write -> nginx -t -> reload; a failure anywhere = the old content is put back
// (and nginx is reloaded again if the reload was already tried). Safeguards: the device in use must not be removed from the list, the list must not be empty,
// and loopback and the Mac mini itself are always allowed.
package panelaccess

import (
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/store"
)

const (
	snippetName = "panel_devices.conf"
	panelSite   = "panel"
	maxEntries  = 64
	keepBackups = 10
)

var loopback = []string{"127.0.0.1", "::1"}

func snippetPath(a *core.App) string { return filepath.Join(a.NginxDir, "snippets", snippetName) }
func tailnetInclude(a *core.App) string {
	return "include " + filepath.Join(a.NginxDir, "snippets", "tailnet_only.conf") + ";"
}

// guardLines: word for word what `macpanel waf` puts at the end of a list of its own (NOTE_SERVER in cli/labcli/waf.py). The brackets make it a pattern: no error
// while the file does not exist.
func guardLines(a *core.App) string {
	return "# The log for the statistics, blocked addresses and request rules (`lab waf`).\ninclude " + filepath.Join(a.NginxDir, "guard") + "/server[.]conf;\n"
}

func devicesInclude(a *core.App) string { return "include " + snippetPath(a) + ";" }

// The mode according to panel.conf: "devices" (uses the device list), "tailnet" (every tailnet device; not active yet) or "unknown" (the file is missing or has
// an unknown shape; the panel changes nothing).
func modeOf(a *core.App, conf string) string {
	dev, tail := strings.Count(conf, devicesInclude(a)), strings.Count(conf, tailnetInclude(a))
	servers := strings.Count(conf, "server {")
	switch {
	case conf == "":
		return "unknown"
	case dev > 0 && tail == 0 && dev >= servers:
		return "devices"
	case tail > 0 && dev == 0 && tail >= servers:
		return "tailnet"
	}
	return "unknown"
}

type entry struct {
	IP      string `json:"ip"`
	Comment string `json:"comment"`
}

// parseSnippet reads the lines "allow X;  # comment". Any line other than "deny all;", comments and empty lines counts as another rule (custom) that will be
// lost when the list is rewritten.
func parseSnippet(s string) (entries []entry, custom int) {
	for _, ln := range strings.Split(s, "\n") {
		body, comment, _ := strings.Cut(ln, "#")
		body = strings.TrimSpace(body)
		if body == "" || body == "deny all;" || strings.HasPrefix(body, "include ") && strings.HasSuffix(body, "/guard/server[.]conf;") {
			continue
		}
		f := strings.Fields(strings.TrimSuffix(body, ";"))
		if len(f) == 2 && f[0] == "allow" && strings.HasSuffix(body, ";") && validAddr(f[1]) {
			entries = append(entries, entry{IP: canon(f[1]), Comment: core.SafeName(comment, 60)})
			continue
		}
		custom++
	}
	return entries, custom
}

func validAddr(s string) bool {
	return net.ParseIP(s) != nil || strings.Contains(s, "/") && validCIDR(s)
}

func validCIDR(s string) bool { _, _, err := net.ParseCIDR(s); return err == nil }

func canon(s string) string {
	if ip := net.ParseIP(s); ip != nil {
		return ip.String()
	}
	if _, n, err := net.ParseCIDR(s); err == nil {
		return n.String()
	}
	return s
}

func isLoopback(s string) bool { ip := net.ParseIP(s); return ip != nil && ip.IsLoopback() }

// covers: whether the list of addresses (IP or CIDR) covers ip.
func covers(list []string, ip string) bool {
	p := net.ParseIP(ip)
	if p == nil {
		return false
	}
	for _, x := range list {
		if q := net.ParseIP(x); q != nil && q.Equal(p) {
			return true
		}
		if _, n, err := net.ParseCIDR(x); err == nil && n.Contains(p) {
			return true
		}
	}
	return false
}

type deviceView struct {
	core.TailDevice
	Allowed bool `json:"allowed"` // all IPs of the device are in the list
	Partial bool `json:"partial"` // only some of the IPs
	Client  bool `json:"client"`  // the device this request comes from
}

type status struct {
	Mode         string       `json:"mode"`
	Host         string       `json:"host"`
	SHA          string       `json:"sha"`
	Exists       bool         `json:"exists"`
	Custom       int          `json:"custom"`
	Devices      []deviceView `json:"devices"`
	Others       []entry      `json:"others"` // addresses in the list that are not a known tailnet device
	ClientIP     string       `json:"client_ip"`
	ClientDevice string       `json:"client_device"`
	ClientLocal  bool         `json:"client_local"`
	TailnetError *string      `json:"tailnet_error"`
	NoTailscale  bool         `json:"no_tailscale"` // not installed
	Backups      int          `json:"backups"`
}

func readFile(p string) (string, bool) {
	b, err := os.ReadFile(p)
	if err != nil {
		return "", false
	}
	return string(b), true
}

func build(a *core.App, r *http.Request) status {
	conf, _ := readFile(a.SiteFile(panelSite))
	snip, exists := readFile(snippetPath(a))
	st := status{Mode: modeOf(a, conf), Host: "panel." + a.TLD, Exists: exists, Devices: []deviceView{}, Others: []entry{}, ClientIP: a.ClientIP(r)}
	if exists {
		st.SHA = crypto.Sha256hex(snip)
	}
	st.ClientLocal = isLoopback(st.ClientIP)
	entries, custom := parseSnippet(snip)
	st.Custom = custom
	allowed := []string{}
	for _, e := range entries {
		allowed = append(allowed, e.IP)
	}
	tn := core.Tailnet(a)
	if tn.Err != "" {
		st.TailnetError, st.NoTailscale = &tn.Err, tn.Missing
	}
	known := map[string]bool{}
	for _, d := range tn.Devices {
		v := deviceView{TailDevice: d}
		n := 0
		for _, ip := range d.IPs {
			known[ip] = true
			if covers(allowed, ip) {
				n++
			}
		}
		// While it is not active (tailnet_only), every tailnet device is allowed: the initial list = all devices.
		v.Allowed = d.Self || (st.Mode == "tailnet" && !exists) || n == len(d.IPs)
		v.Partial = !v.Allowed && n > 0
		v.Client = covers(d.IPs, st.ClientIP)
		if v.Client {
			st.ClientDevice = d.Name
		}
		st.Devices = append(st.Devices, v)
	}
	sort.SliceStable(st.Devices, func(i, j int) bool {
		if st.Devices[i].Self != st.Devices[j].Self {
			return st.Devices[i].Self
		}
		return strings.ToLower(st.Devices[i].Name) < strings.ToLower(st.Devices[j].Name)
	})
	for _, e := range entries {
		if !known[e.IP] && !isLoopback(e.IP) {
			st.Others = append(st.Others, e)
		}
	}
	st.Backups = len(backups(a, snippetName))
	return st
}

// Status: GET /api/security/panel-access.
func Status(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.HumanOnly(w, ss) || !core.AdminOnly(w, ss) {
		return
	}
	core.WriteJSON(w, 200, build(a, r))
}

// Render produces the content of the snippet: loopback, the Mac mini itself, then the chosen devices (with their name as a comment).
// Render writes the list. guard: the line with the pages that nginx shows itself, so that a device that is not listed gets one as well.
func Render(self []entry, picked []entry, guard string) string {
	var b strings.Builder
	b.WriteString("# Devices allowed to open the panel. Written by the panel (Security > Devices allowed to open the panel).\n")
	b.WriteString("# The first rule that matches wins; anything not listed is refused. The previous version is kept in the nginx folder.\n")
	for _, ip := range loopback {
		fmt.Fprintf(&b, "allow %s;\n", ip)
	}
	seen := map[string]bool{"127.0.0.1": true, "::1": true}
	for _, list := range [][]entry{self, picked} {
		for _, e := range list {
			if seen[e.IP] {
				continue
			}
			seen[e.IP] = true
			if e.Comment != "" {
				fmt.Fprintf(&b, "allow %s;  # %s\n", e.IP, e.Comment)
			} else {
				fmt.Fprintf(&b, "allow %s;\n", e.IP)
			}
		}
	}
	b.WriteString("deny all;\n" + guard)
	return b.String()
}

type applyIn struct {
	IPs    []string `json:"ips"`
	SHA    string   `json:"sha"`
	Enable bool     `json:"enable"`
}

// Apply: POST /api/security/panel-access. Admin, step-up verification, recorded in the audit.
func Apply(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.HumanOnly(w, ss) || !core.AdminOnly(w, ss) {
		return
	}
	var in applyIn
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if len(in.IPs) == 0 {
		core.WriteError(w, 400, "pilih minimal satu perangkat selain Mac ini")
		return
	}
	if len(in.IPs) > maxEntries {
		core.WriteError(w, 400, fmt.Sprintf("paling banyak %d alamat", maxEntries))
		return
	}
	picked := []entry{}
	for _, x := range in.IPs {
		x = strings.TrimSpace(x)
		if !(core.IsTailnetIP(x) || core.IsTailnetNet(x)) {
			core.WriteError(w, 400, "alamat ditolak (hanya IP atau rentang di dalam Tailscale): "+store.Clean(x, 50))
			return
		}
		picked = append(picked, entry{IP: canon(x)})
	}
	tn := core.Tailnet(a)
	if tn.Err != "" {
		core.WriteError(w, 409, "daftar perangkat Tailscale tidak terbaca, jadi perubahan ditunda: "+tn.Err)
		return
	}
	self := []entry{}
	for _, d := range tn.Devices {
		for _, ip := range d.IPs {
			if d.Self {
				self = append(self, entry{IP: ip, Comment: d.Name + " (mesin ini)"})
			}
		}
	}
	for i := range picked {
		if d := tn.DeviceOf(picked[i].IP); d != nil {
			picked[i].Comment = d.Name
		}
	}
	final := append([]string{}, loopback...)
	for _, l := range [][]entry{self, picked} {
		for _, e := range l {
			final = append(final, e.IP)
		}
	}
	client := a.ClientIP(r)
	if !isLoopback(client) && !covers(final, client) {
		name := tn.NameOf(client)
		if name == "" {
			name = client
		}
		core.WriteError(w, 400, "perangkat yang sedang Anda pakai ("+name+") tidak ada di daftar; centang perangkat ini supaya Anda tidak terkunci")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Mu.Lock()
	defer a.Mu.Unlock()
	confPath := a.SiteFile(panelSite)
	conf, _ := readFile(confPath)
	mode := modeOf(a, conf)
	switch {
	case mode == "unknown":
		core.WriteError(w, 409, "config situs panel tidak dikenali (tidak memakai tailnet_only.conf maupun "+snippetName+"); tidak ada yang diubah")
		return
	case mode == "tailnet" && !in.Enable:
		core.WriteError(w, 409, "daftar perangkat belum aktif untuk panel; aktifkan dulu")
		return
	}
	old, existed := readFile(snippetPath(a))
	cur := ""
	if existed {
		cur = crypto.Sha256hex(old)
	}
	if in.SHA != cur {
		core.WriteError(w, 409, "daftar berubah sejak halaman dibuka; muat ulang lalu coba lagi")
		return
	}
	guard := guardLines(a)
	if existed && !strings.Contains(old, guard) { // `macpanel waf` has not put it there yet; a site with this list may still have a line of its own, and nginx refuses two
		guard = ""
	}
	content := Render(self, picked, guard)
	var newConf string
	if mode == "tailnet" {
		newConf = strings.ReplaceAll(conf, tailnetInclude(a), devicesInclude(a))
	}
	if err := applyFiles(a, existed, old, content, conf, newConf); err != nil {
		var ae applyErr
		if errors.As(err, &ae) {
			body := core.ErrBody(ae.msg)
			body["output"] = core.Scrub(ae.out)
			core.WriteJSON(w, 422, body)
			return
		}
		core.WriteError(w, 500, err.Error())
		return
	}
	names := []string{}
	for _, e := range picked {
		if e.Comment != "" {
			names = append(names, e.Comment)
		} else {
			names = append(names, e.IP)
		}
	}
	action := "panel_access_set"
	if mode == "tailnet" {
		action = "panel_access_enable"
	}
	a.Store.Audit(ss.User, action, fmt.Sprintf("%d perangkat: %s", len(picked), strings.Join(names, ", ")), client, a.Now())
	core.WriteJSON(w, 200, build(a, r))
}

type applyErr struct{ msg, out string }

func (e applyErr) Error() string { return e.msg }

// applyFiles: backup -> atomic write -> nginx -t -> reload, with automatic rollback. An empty newConf = panel.conf is not changed.
func applyFiles(a *core.App, existed bool, old, content, conf, newConf string) error {
	snip, confPath := snippetPath(a), a.SiteFile(panelSite)
	if err := os.MkdirAll(filepath.Dir(snip), 0o755); err != nil {
		return fmt.Errorf("gagal menyiapkan folder snippet: %w", err)
	}
	stamp := a.Now().Format("20060102-150405")
	if existed {
		if err := backup(a, snippetName, stamp, old); err != nil {
			return err
		}
	}
	if newConf != "" {
		if err := backup(a, panelSite+".conf", stamp, conf); err != nil {
			return err
		}
	}
	restore := func() {
		if existed {
			_ = atomicWrite(snip, old)
		} else {
			_ = os.Remove(snip)
		}
		if newConf != "" {
			_ = atomicWrite(confPath, conf)
		}
	}
	if err := atomicWrite(snip, content); err != nil {
		restore()
		return fmt.Errorf("gagal menulis daftar: %w", err)
	}
	if newConf != "" {
		if err := atomicWrite(confPath, newConf); err != nil {
			restore()
			return fmt.Errorf("gagal menulis config panel: %w", err)
		}
	}
	if t := a.RunLab([]string{"nginx", "test"}, ""); t.Code != 0 {
		restore()
		return applyErr{"nginx -t gagal, berkas lama dipulihkan", t.Out}
	}
	if rl := a.RunLab([]string{"nginx", "reload"}, ""); rl.Code != 0 {
		restore()
		a.RunLab([]string{"nginx", "reload"}, "")
		return applyErr{"reload nginx gagal, berkas lama dipulihkan", rl.Out}
	}
	return nil
}

func atomicWrite(path, content string) error {
	tmp := filepath.Join(filepath.Dir(path), "."+filepath.Base(path)+".tmp") // does not end in .conf: nginx does not include it
	if err := os.WriteFile(tmp, []byte(content), 0o644); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// backup writes <NginxDir>/<name>.bak-<stamp> (outside snippets/ and sites/, so nginx never includes it) and keeps the newest keepBackups backups.
func backup(a *core.App, name, stamp, content string) error {
	p := filepath.Join(a.NginxDir, name+".bak-"+stamp)
	for i := 2; ; i++ {
		if _, err := os.Stat(p); errors.Is(err, os.ErrNotExist) {
			break
		}
		p = filepath.Join(a.NginxDir, fmt.Sprintf("%s.bak-%s-%d", name, stamp, i))
	}
	if err := os.WriteFile(p, []byte(content), 0o644); err != nil {
		return fmt.Errorf("gagal membuat cadangan: %w", err)
	}
	list := backups(a, name)
	for i := 0; i+keepBackups < len(list); i++ {
		_ = os.Remove(list[i])
	}
	return nil
}

// backups: the backups of the file name, oldest first.
func backups(a *core.App, name string) []string {
	m, _ := filepath.Glob(filepath.Join(a.NginxDir, name+".bak-*"))
	sort.Strings(m)
	return m
}
