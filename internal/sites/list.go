package sites

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/pem"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

type SiteRow struct {
	SiteInfo
	Enabled bool  `json:"enabled"`
	HTTP    int   `json:"http"`
	MS      int   `json:"ms"`
	SSLDays *int  `json:"ssl_days"`
	Created int64 `json:"created"`
	Maint   bool  `json:"maint"` // visitors get the maintenance page
	// Copy: a test copy of another site. It is never checked: that would wake it up every minute, and what is being tried out may be broken.
	Copy *CopyOf `json:"copy,omitempty"`
	// Isolate, for an admin: on, trial (what would be refused is only noted), off, or no: this site cannot be isolated.
	Isolate string `json:"isolate,omitempty"`
}

type CopyOf struct {
	Parent string `json:"parent"`
	Branch string `json:"branch"`
	State  string `json:"state"`
}

func sslDays(a *core.App, host string) *int {
	b, err := os.ReadFile(a.CertDir + "/" + host + ".pem")
	if err != nil {
		return nil
	}
	blk, _ := pem.Decode(b)
	if blk == nil {
		return nil
	}
	c, err := x509.ParseCertificate(blk.Bytes)
	if err != nil {
		return nil
	}
	d := int(c.NotAfter.Sub(a.Now()).Hours() / 24)
	return &d
}

// probeSite checks a site through loopback only (127.0.0.1:443 with the SNI of that site); never through another address.
func probeSite(a *core.App, host string) (int, int) {
	start := time.Now()
	d := net.Dialer{Timeout: 2 * time.Second}
	conn, err := d.Dial("tcp", a.ProbeAddr)
	if err != nil {
		return 0, 0
	}
	defer conn.Close()
	_ = conn.SetDeadline(time.Now().Add(3 * time.Second))
	tc := tls.Client(conn, &tls.Config{InsecureSkipVerify: true, ServerName: host, NextProtos: []string{"http/1.1"}})
	if tc.Handshake() != nil {
		return 0, 0
	}
	req := "GET / HTTP/1.1\r\nHost: " + host + "\r\nConnection: close\r\nUser-Agent: panel-probe\r\n\r\n"
	if _, err := tc.Write([]byte(req)); err != nil {
		return 0, 0
	}
	buf := make([]byte, 64)
	n, _ := tc.Read(buf)
	line := string(buf[:n])
	if !strings.HasPrefix(line, "HTTP/") || len(line) < 12 {
		return 0, 0
	}
	code, _ := strconv.Atoi(line[9:12])
	return code, int(time.Since(start).Milliseconds())
}

// Failing is what "down" means on the Website page, in the alerts and in the history. probed: without a check HTTP 0 says nothing.
func (s *SiteRow) Failing(probed bool) bool {
	return s.Enabled && s.Copy == nil && (s.HTTP == 0 && probed || s.HTTP >= 500)
}

// Project: the Docker project that this site forwards to, by the port it publishes ("" = none).
func (s *SiteRow) Project(owners map[string]string) string {
	if s.Mode != "proxy" {
		return ""
	}
	return owners[s.Target]
}

// probe: one check of a site. at is zero when it says nothing about a moment.
type probe struct {
	code, ms int
	at       time.Time
}

type probeCache struct {
	mu   sync.Mutex
	last map[string]probe                          // by host
	ask  func(a *core.App, host string) (int, int) // nil = probeSite; a test that runs hundreds of rounds needs no network
}

const (
	probeFresh = 30 * time.Second
	probeMax   = 10 * time.Second // longer than the limits in probeSite: the Mac slept in the middle of it
)

// between is the time on the clock of the wall, which goes on while the Mac sleeps.
func between(from, to time.Time) time.Duration { return to.Round(0).Sub(from.Round(0)) }

// probeAll checks the active sites, at most limit at the same time, and gives one result per row. A result that is younger than fresh is used again.
func probeAll(ctx context.Context, a *core.App, rows []SiteRow, fresh time.Duration, limit int) []probe {
	out, c := make([]probe, len(rows)), core.Local[probeCache](a, "probes")
	if a.ProbeAddr == "" {
		return out
	}
	ask := c.ask
	if ask == nil {
		ask = probeSite
	}
	var wg sync.WaitGroup
	room := make(chan struct{}, max(limit, 1))
	for i, s := range rows {
		if !s.Enabled || s.Copy != nil {
			continue
		}
		c.mu.Lock()
		old, ok := c.last[s.Host]
		c.mu.Unlock()
		if age := between(old.at, a.Now()); ok && !old.at.IsZero() && age >= 0 && age < fresh {
			out[i] = old
			continue
		}
		room <- struct{}{}
		if ctx.Err() != nil {
			break
		}
		wg.Add(1)
		go func() {
			defer func() { <-room; wg.Done() }()
			p := probe{at: a.Now()}
			p.code, p.ms = ask(a, s.Host)
			if took := between(p.at, a.Now()); took < 0 || took > probeMax {
				p.at = time.Time{}
			}
			out[i] = p
			c.mu.Lock()
			defer c.mu.Unlock()
			if c.last == nil {
				c.last = map[string]probe{}
			}
			c.last[s.Host] = p
		}()
	}
	wg.Wait()
	return out
}

func ListSiteRows(a *core.App) []SiteRow {
	rows := siteRows(a)
	for i, p := range probeAll(context.Background(), a, rows, 0, len(rows)) {
		rows[i].HTTP, rows[i].MS = p.code, p.ms
	}
	return rows
}

// LastRows: every site with the result of its last check, without a new one. seen is false for a site that has not been checked yet.
func LastRows(a *core.App) (rows []SiteRow, seen map[string]bool) {
	rows, seen = siteRows(a), map[string]bool{}
	c := core.Local[probeCache](a, "probes")
	c.mu.Lock()
	defer c.mu.Unlock()
	for i := range rows {
		if p, ok := c.last[rows[i].Host]; ok {
			rows[i].HTTP, rows[i].MS, seen[rows[i].Name] = p.code, p.ms, true
		}
	}
	return rows, seen
}

// siteRows: every site, by name, without a check.
func siteRows(a *core.App) []SiteRow {
	base := listSites(a)
	rows := make([]SiteRow, 0, len(base)+2)
	active := map[string]bool{}
	for _, s := range base {
		rows = append(rows, SiteRow{SiteInfo: s, Enabled: true})
		active[s.Name] = true
	}
	dis, _ := filepath.Glob(filepath.Join(a.SitesDir, "*.conf.disabled"))
	for _, f := range dis {
		name := strings.TrimSuffix(filepath.Base(f), ".conf.disabled")
		// A leftover .disabled next to an active .conf is not a second site: nginx only loads .conf.
		if !core.SiteRE.MatchString(name) || active[name] {
			continue
		}
		b, _ := os.ReadFile(f)
		rows = append(rows, SiteRow{SiteInfo: siteInfo(a, name, string(b)), Enabled: false})
	}
	pages := readPages(a)
	copies, _ := a.Copies()
	for i := range rows {
		rows[i].Copy = copyOf(copies, rows[i].Name)
		rows[i].Maint = pages[rows[i].Name].Maint
		if fi, err := os.Stat(a.SiteFile(rows[i].Name)); err == nil {
			rows[i].Created = fi.ModTime().Unix()
		}
		rows[i].SSLDays = sslDays(a, rows[i].Host)
	}
	sortSiteRows(rows)
	return rows
}

func sortSiteRows(rows []SiteRow) {
	for i := 1; i < len(rows); i++ {
		for j := i; j > 0 && rows[j].Name < rows[j-1].Name; j-- {
			rows[j], rows[j-1] = rows[j-1], rows[j]
		}
	}
}

func SitesRich(a *core.App, w http.ResponseWriter, _ *http.Request, ss *store.Session) {
	rows := slices.DeleteFunc(ListSiteRows(a), func(s SiteRow) bool { return !core.SeesSite(ss, s.Name) })
	if ss.Role == store.RoleAdmin {
		markIsolated(a, rows)
	}
	core.WriteJSON(w, 200, map[string]any{"sites": rows})
}

func SiteToggle(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name := r.PathValue("name")
	act := r.PathValue("action")
	if !core.SiteRE.MatchString(name) || core.ProtectedSites[name] {
		core.WriteError(w, 400, "situs ini dilindungi atau namanya tidak valid")
		return
	}
	if act != "enable" && act != "disable" {
		core.WriteError(w, 400, "aksi harus enable atau disable")
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if act == "disable" && !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "site_"+act, name, a.Mutate([]string{"site", act, name}, ""))
}

type SiteInfo struct {
	Name   string `json:"name"`
	Host   string `json:"host"`
	Mode   string `json:"mode"`
	Target string `json:"target"`
	PHP    string `json:"php,omitempty"`
	System bool   `json:"system"`
}

// apacheRootRE reads DocumentRoot from the Apache vhost that `macpanel apache` creates (its only writer).
var apacheRootRE = regexp.MustCompile(`(?m)^\s*DocumentRoot\s+"([^"]+)"`)

var phpSockRE = regexp.MustCompile(`php-fpm-dev-([0-9]\.[0-9]{1,2})\.sock`)

var proxyRE = regexp.MustCompile(`proxy_pass http://127\.0\.0\.1:(\d+)`)

var rootRE = regexp.MustCompile(`(?m)^\s*root\s+([^;]+);`)

func readApacheVhost(a *core.App, name string) ([]byte, error) {
	if a.ApacheDir == "" {
		return nil, os.ErrNotExist
	}
	return os.ReadFile(filepath.Join(a.ApacheDir, name+".conf"))
}

// apachePort: Apache only listens here (PORT in cli/labcli/apache.py). A vhost left behind next to a proxy to another port is not an Apache site.
const apachePort = "8080"

// siteInfo reads the type, target and PHP version from the nginx config (and from its Apache vhost, if any). The same for active and paused sites.
func siteInfo(a *core.App, name, txt string) SiteInfo {
	s := SiteInfo{Name: name, Host: name + "." + a.TLD, Mode: "kustom", System: core.ProtectedSites[name]}
	proxy := proxyRE.FindStringSubmatch(txt)
	if ab, err := readApacheVhost(a, name); err == nil && proxy != nil && proxy[1] == apachePort {
		s.Mode = "apache"
		if m := apacheRootRE.FindStringSubmatch(string(ab)); m != nil {
			s.Target = m[1]
		}
		if m := phpSockRE.FindStringSubmatch(string(ab)); m != nil {
			s.PHP = m[1]
		}
	} else if m := phpSockRE.FindStringSubmatch(txt); m != nil {
		s.Mode, s.PHP = "php", m[1]
	} else if proxy != nil {
		s.Mode, s.Target = "proxy", proxy[1]
	} else if rootRE.MatchString(txt) {
		s.Mode = "statis"
	}
	if m := rootRE.FindStringSubmatch(txt); m != nil && s.Mode != "proxy" {
		s.Target = strings.TrimSpace(m[1])
	}
	return s
}

func listSites(a *core.App) []SiteInfo {
	out := []SiteInfo{}
	files, _ := filepath.Glob(filepath.Join(a.SitesDir, "*.conf"))
	sort.Strings(files)
	for _, f := range files {
		b, _ := os.ReadFile(f)
		out = append(out, siteInfo(a, strings.TrimSuffix(filepath.Base(f), ".conf"), string(b)))
	}
	return out
}

func SiteAdd(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Name, Target, PHP        string
		Apache, WordPress, Build bool
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !core.SiteRE.MatchString(in.Name) || core.ProtectedSites[in.Name] {
		core.WriteError(w, 400, "nama situs tidak valid atau dicadangkan")
		return
	}
	if !a.NameFree(w, in.Name) {
		return
	}
	target, err := a.ValidTarget(in.Target)
	if err != nil && in.Build { // a build folder that does not exist yet: lab makes it
		if t, ok := buildTarget(a, in.Target); ok {
			target, err = t, nil
		}
	}
	if err != nil {
		core.WriteError(w, 400, err.Error())
		return
	}
	args := []string{"site", "add", in.Name, target}
	if in.Build {
		args = append(args, "--build")
	}
	if in.PHP != "" {
		if !core.ValidPHP(in.PHP) || core.NumRE.MatchString(target) {
			core.WriteError(w, 400, "versi PHP tidak valid, atau PHP butuh folder (bukan port)")
			return
		}
		args = append(args, "--php", in.PHP)
		if in.WordPress && !in.Apache { // run every .php file, not only index.php; Apache already does
			args = append(args, "--wordpress")
		}
	}
	if in.Apache {
		if core.NumRE.MatchString(target) {
			core.WriteError(w, 400, "Apache butuh folder, bukan port")
			return
		}
		args = append(args, "--apache")
	}
	forget(a, in.Name)
	a.Record(w, ss, a.ClientIP(r), "site_add", in.Name, a.Mutate(args, ""))
}

// forget drops what the panel stores for a name that no longer has a site: the webhook (its secret and steps) and the basic password users. Called after a
// delete, and before a create (the old site may have been removed in the terminal): a new site with the same name must not inherit it.
func forget(a *core.App, name string) {
	for _, f := range []string{a.SiteFile(name), a.SiteFile(name) + ".disabled"} {
		if _, err := os.Stat(f); err == nil {
			return
		}
	}
	a.Store.DeleteHook(name)
	_ = a.Store.RemoveTraffic(name, a.Now().Unix())
	a.Store.ForgetSiteAccess(name)
	forgetUptime(a, name)
	a.SetCopyGone(name, false)
	a.SetOtherRepo(name, "")
	_ = os.Remove(AuthFile(a, name))
}

func SiteRemove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name := r.PathValue("name")
	var in struct {
		Confirm           string
		Folder, Permanent bool     // delete the project folder too; Permanent when there is no room to keep it first
		Copies            []string // its test copies, which go too: all of them, as the person who confirms has seen them
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !core.SiteRE.MatchString(name) || core.ProtectedSites[name] {
		core.WriteError(w, 400, "situs ini dilindungi atau namanya tidak valid")
		return
	}
	if in.Confirm != name {
		core.WriteError(w, 400, "ketik ulang nama situs untuk konfirmasi")
		return
	}
	all, known := a.Copies()
	if !known {
		core.WriteError(w, 409, "catatan salinan uji tidak terbaca, jadi tidak ada yang diubah")
		return
	}
	if _, copied := all.By[name]; copied { // `macpanel preview remove` also removes its database and what runs for it
		core.WriteError(w, 409, "salinan uji dihapus dari tab Cabang situs asalnya")
		return
	}
	copies := all.Of(name)
	slices.Sort(in.Copies)
	if !slices.Equal(in.Copies, copies) && len(in.Copies)+len(copies) > 0 {
		core.WriteError(w, 409, "salinan uji situs ini berubah; tutup dialog ini lalu ulangi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	gone := func() {
		for _, n := range append(copies, name) {
			forget(a, n)
		}
	}
	if in.Folder { // a large folder on another disk is copied first, which can take longer than the limit for quick actions
		args := []string{"site", "remove", name, "--delete-folder"}
		if in.Permanent {
			args = append(args, "--permanent")
		}
		core.RespondAsync(w, a.StartAsyncThen(ss, a.ClientIP(r), "site_remove_folder", name, args, "", gone))
		return
	}
	if len(copies) > 0 { // each one has a process, a database and a folder of its own
		core.RespondAsync(w, a.StartAsyncThen(ss, a.ClientIP(r), "site_remove", name, []string{"site", "remove", name}, "", gone))
		return
	}
	res := a.Mutate([]string{"site", "remove", name}, "")
	forget(a, name)
	a.Record(w, ss, a.ClientIP(r), "site_remove", name, res)
}
