package traffic

import (
	"net/http"
	"net/netip"
	"regexp"
	"strconv"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

type hitRow struct {
	Site    string `json:"site"`
	IP      string `json:"ip"` // "" = the addresses that no longer fitted
	Rule    string `json:"rule"`
	Verdict string `json:"verdict"`
	N       int64  `json:"n"`
	Last    int64  `json:"last"`
	Path    string `json:"path"`
	UA      string `json:"ua"`
	Country string `json:"cc"`
}

type hitPoint struct {
	T       int64 `json:"t"`
	Stopped int64 `json:"stopped"`
	Seen    int64 `json:"seen"`
}

type countRow struct {
	Name    string `json:"name"`
	Stopped int64  `json:"stopped"`
	Seen    int64  `json:"seen"` // only logged
}

// WAF: the settings of every site, the lists of the owner, and what was seen.
func WAF(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	p, ok := days(w, r, a.Now())
	if !ok {
		return
	}
	var cfg map[string]any
	if _, ok := a.LabData([]string{"waf", "status", "--json"}, a.Timeout, &cfg); !ok {
		core.WriteError(w, 502, "gagal membaca pengaturan WAF")
		return
	}
	_ = Collect(a)
	q := &reader{s: a.Store}
	// Numbers without an address are kept longer than the rest, so they come from a table of their own.
	group := func(table, col string, limit int) []countRow {
		out := []countRow{}
		q.rows(func(scan func(...any) error) error {
			var c countRow
			if err := scan(&c.Name, &c.Stopped, &c.Seen); err != nil {
				return err
			}
			out = append(out, c)
			return nil
		}, "SELECT "+col+",SUM(CASE WHEN verdict='log' THEN 0 ELSE n END),SUM(CASE WHEN verdict='log' THEN n ELSE 0 END) FROM "+table+" WHERE t>=? GROUP BY "+col+" ORDER BY SUM(n) DESC,"+col+" LIMIT ?", p.since, limit)
		return out
	}
	series := []hitPoint{}
	for _, t := range p.starts {
		series = append(series, hitPoint{T: t})
	}
	q.rows(func(scan func(...any) error) error {
		var t, stopped, seen int64
		if err := scan(&t, &stopped, &seen); err != nil {
			return err
		}
		if c := p.column(t); c < len(series) {
			series[c].Stopped, series[c].Seen = series[c].Stopped+stopped, series[c].Seen+seen
		}
		return nil
	}, "SELECT t,SUM(CASE WHEN verdict='log' THEN 0 ELSE n END),SUM(CASE WHEN verdict='log' THEN n ELSE 0 END) FROM waf_num WHERE t>=? GROUP BY t", p.since)
	recent, paths := []hitRow{}, []nameRow{}
	q.rows(func(scan func(...any) error) error {
		var h hitRow
		if err := scan(&h.Site, &h.IP, &h.Rule, &h.Verdict, &h.N, &h.Last, &h.Path, &h.UA, &h.Country); err != nil {
			return err
		}
		recent = append(recent, h)
		return nil
	}, "SELECT site,ip,rule,verdict,n,last,path,ua,cc FROM waf_hit WHERE t>=? ORDER BY last DESC LIMIT 200", p.since)
	q.rows(func(scan func(...any) error) error {
		var x nameRow
		if err := scan(&x.Name, &x.N); err != nil {
			return err
		}
		paths = append(paths, x)
		return nil
	}, "SELECT name,SUM(n) AS c FROM traffic_dim WHERE day>=? AND kind=? GROUP BY name ORDER BY c DESC, name LIMIT 10", p.since, store.DimAttack)
	out := map[string]any{"days": p.n, "detail_days": KeepDays(a.Store), "on": cfg["on"], "rates": cfg["rates"], "sites": cfg["sites"], "ips": cfg["ips"], "blocks": cfg["blocks"], "damaged": cfg["damaged"],
		"series": series, "by_rule": group("waf_num", "rule", 20), "by_site": group("waf_num", "site", 200), "by_ip": group("waf_hit", "ip", 20), "by_country": group("waf_hit", "cc", 20),
		"paths": paths, "recent": recent, "visitors": recentVisitors(a, listRules(cfg["ips"]))}
	out["auto"], out["urgent"] = autoOf(a)
	var held int64 // not in the other numbers: about right only, and most of it is nobody that was refused
	q.one(&held, "SELECT COALESCE(SUM(n),0) FROM waf_held WHERE t>=?", p.since)
	out["held"] = held
	describe(q, cfg, p.since)
	if q.err != nil {
		core.WriteError(w, 500, "gagal membaca statistik")
		return
	}
	core.WriteJSON(w, 200, out)
}

// WAFInstall sets it up where the upgrade could not (for example an nginx.conf of one's own that has been adjusted since).
func WAFInstall(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "waf_install", "", a.Mutate([]string{"waf", "install"}, ""))
}

func WAFSite(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, false)
	if !ok {
		return
	}
	var in struct {
		Mode  string
		Rate  *int
		Login *bool
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	args := []string{"waf", "site", name}
	switch in.Mode {
	case "":
	case "log", "block", "off":
		args = append(args, "--mode", in.Mode)
	default:
		core.WriteError(w, 400, "mode WAF: log, block, atau off")
		return
	}
	if in.Rate != nil {
		switch *in.Rate {
		case 0, 2, 5, 10, 20, 50:
			args = append(args, "--rate", strconv.Itoa(*in.Rate))
		default:
			core.WriteError(w, 400, "batas laju: 0, 2, 5, 10, 20, atau 50 permintaan per detik")
			return
		}
	}
	if in.Login != nil {
		args = append(args, "--login", map[bool]string{true: "on", false: "off"}[*in.Login])
	}
	if len(args) == 3 {
		core.WriteError(w, 400, "tidak ada yang diubah")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	res := a.Mutate(args, "")
	if res.Code == 0 && in.Mode != "" { // the audit log only says that something was changed
		_ = a.Store.AddGuard(store.GuardEvent{T: a.Now().Unix(), Kind: "mode", Sites: []string{name}, Why: in.Mode, User: ss.User})
	}
	a.Record(w, ss, a.ClientIP(r), "waf_site", name, res)
}

const (
	maxSites = 200 // names in one request
	maxBody  = 2 * core.MaxBodySize
)

// siteFlags checks where an entry holds; no names = everywhere.
func siteFlags(w http.ResponseWriter, sites []string) ([]string, bool) {
	out := []string{}
	for _, n := range sites {
		if !core.SiteRE.MatchString(n) || n == "panel" || len(sites) > maxSites {
			core.WriteError(w, 400, "nama situs tidak valid")
			return nil, false
		}
		out = append(out, "--site", n)
	}
	return out, true
}

func WAFIP(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Action, IP, Note string
		Sites            []string
	}
	if !core.DecodeJSONLimit(w, r, &in, maxBody) {
		return
	}
	if in.Action != "block" && in.Action != "allow" && in.Action != "remove" {
		core.WriteError(w, 400, "aksi IP: block, allow, atau remove")
		return
	}
	var net netip.Prefix
	if ip, err := netip.ParseAddr(in.IP); err == nil && ip.Zone() == "" {
		net = netip.PrefixFrom(ip.Unmap(), ip.Unmap().BitLen())
	} else if net, err = netip.ParsePrefix(in.IP); err != nil {
		core.WriteError(w, 400, "alamat IP tidak valid (contoh: 203.0.113.7 atau 203.0.113.0/24)")
		return
	}
	// On chosen sites it is allowed: that is how somebody tries out a block. The panel stays open either way.
	if me, err := netip.ParseAddr(a.ClientIP(r)); err == nil && in.Action == "block" && len(in.Sites) == 0 && net.Contains(me.Unmap()) {
		core.WriteError(w, 400, "itu alamat perangkat yang sedang Anda pakai; pilih situs tertentu bila memang ingin mencobanya")
		return
	}
	if len(in.Note) > 80 {
		core.WriteError(w, 400, "catatan maksimal 80 karakter")
		return
	}
	where, ok := siteFlags(w, in.Sites)
	if !ok || !a.RequireStepUp(w, ss) {
		return
	}
	args := append([]string{"waf", "ip", in.Action, in.IP}, where...)
	if in.Note != "" {
		args = append(args, "--note="+in.Note)
	}
	a.Record(w, ss, a.ClientIP(r), "waf_ip", in.Action+" "+in.IP, guarded(a, ss.User, in.Action, args))
}

// What a value of each kind looks like. `macpanel waf` applies the same rules again.
var (
	uaRE      = regexp.MustCompile(`^[ -~]{3,120}$`)
	pathRE    = regexp.MustCompile(`^/[^?#]{1,199}$`)
	countryRE = regexp.MustCompile(`^(?i:[A-Z]{2}|T1)$`)
)

// WAFRule blocks by browser name, page or country.
func WAFRule(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Action, Kind, Value, Note string
		Only                      bool
		Sites                     []string
	}
	if !core.DecodeJSONLimit(w, r, &in, maxBody) {
		return
	}
	if in.Action != "add" && in.Action != "remove" || in.Kind != "ua" && in.Kind != "path" && in.Kind != "country" {
		core.WriteError(w, 400, "jenis blokir: ua, path, atau country")
		return
	}
	in.Value = strings.TrimSpace(in.Value)
	if in.Value == "" || len(in.Value) > 200 || store.Clean(in.Value, len(in.Value)) != in.Value {
		core.WriteError(w, 400, "isi blokir kosong, terlalu panjang, atau memuat karakter yang tidak bisa dipakai")
		return
	}
	switch {
	case in.Kind == "ua" && !uaRE.MatchString(in.Value):
		core.WriteError(w, 400, "nama browser: 3-120 karakter biasa, misalnya AhrefsBot")
		return
	case in.Kind == "path" && !pathRE.MatchString(in.Value):
		core.WriteError(w, 400, "alamat halaman diawali / dan tanpa tanda tanya, misalnya /admin atau /*.sql")
		return
	case in.Kind == "country" && !countryRE.MatchString(in.Value):
		core.WriteError(w, 400, "kode negara dua huruf, misalnya ID")
		return
	}
	if in.Kind == "ua" && in.Action == "add" && len(in.Sites) == 0 && strings.Contains(strings.ToLower(r.UserAgent()), strings.ToLower(in.Value)) {
		core.WriteError(w, 400, "itu nama browser yang sedang Anda pakai; pilih situs tertentu bila memang ingin mencobanya")
		return
	}
	if len(in.Note) > 80 {
		core.WriteError(w, 400, "catatan maksimal 80 karakter")
		return
	}
	where, ok := siteFlags(w, in.Sites)
	if !ok || !a.RequireStepUp(w, ss) {
		return
	}
	args := append([]string{"waf", "rule", in.Action, in.Kind, "--value=" + in.Value}, where...)
	if in.Only {
		args = append(args, "--only")
	}
	if in.Note != "" {
		args = append(args, "--note="+in.Note)
	}
	a.Record(w, ss, a.ClientIP(r), "waf_rule", in.Action+" "+in.Value, a.Mutate(args, ""))
}
