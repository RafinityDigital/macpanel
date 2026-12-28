package traffic

import (
	"net/http"
	"net/netip"
	"os"
	"strconv"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

type point struct {
	T   int64 `json:"t"`
	Req int64 `json:"req"`
	E5  int64 `json:"e5"`
}

type pageRow struct {
	Path string `json:"path"` // "" = the pages that no longer fitted
	N    int64  `json:"n"`
	E5   int64  `json:"e5"`
	Avg  int64  `json:"avg_ms"`
	Max  int64  `json:"max_ms"`
}

type ipRow struct {
	IP string `json:"ip"`
	N  int64  `json:"n"`
}

// days reads ?days= (1, 7 or 30) and gives the start of that period. One day is the last 24 hours; the others start at midnight.
func days(w http.ResponseWriter, r *http.Request, now time.Time) (n int, since int64, ok bool) {
	switch q := r.URL.Query().Get("days"); q {
	case "", "7":
		n = 7
	case "1", "30":
		n, _ = strconv.Atoi(q)
	default:
		core.WriteError(w, 400, "days: 1, 7, atau 30")
		return 0, 0, false
	}
	if n == 1 {
		return 1, now.Unix() - now.Unix()%3600 - 23*3600, true
	}
	return n, dayOf(now.AddDate(0, 0, 1-n)), true
}

// Site: the visits of one site.
func Site(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteParam(w, r, false)
	if !ok {
		return
	}
	now := a.Now()
	n, since, ok := days(w, r, now)
	if !ok {
		return
	}
	_ = Collect(a)
	_, logErr := os.Stat(LogFile(a))
	var sum store.Visits
	var visitors, blocked, first int64
	series, pages, slow, failing, ips := []point{}, []pageRow{}, []pageRow{}, []pageRow{}, []ipRow{}
	hourly := map[int64]*point{}
	err := a.Store.Rows(func(scan func(...any) error) error {
		var t int64
		var v store.Visits
		if err := scan(&t, &v.Req, &v.E4, &v.E5, &v.Bytes, &v.MS); err != nil {
			return err
		}
		sum.Req, sum.E4, sum.E5, sum.Bytes, sum.MS = sum.Req+v.Req, sum.E4+v.E4, sum.E5+v.E5, sum.Bytes+v.Bytes, sum.MS+v.MS
		if n > 1 {
			t = dayOf(time.Unix(t, 0).In(now.Location()))
		}
		if hourly[t] == nil {
			hourly[t] = &point{T: t}
		}
		hourly[t].Req += v.Req
		hourly[t].E5 += v.E5
		return nil
	}, "SELECT t,req,e4,e5,bytes,ms FROM traffic WHERE site=? AND t>=? ORDER BY t", name, since)
	for t := time.Unix(since, 0).In(now.Location()); !t.After(now); { // hours and days without a visit are zero, not missing
		p := hourly[t.Unix()]
		if p == nil {
			p = &point{T: t.Unix()}
		}
		series = append(series, *p)
		if n == 1 {
			t = t.Add(time.Hour)
		} else {
			t = t.AddDate(0, 0, 1)
		}
	}
	day := dayOf(time.Unix(since, 0).In(now.Location()))
	list := func(to *[]pageRow, having, order string) {
		if err == nil {
			err = a.Store.Rows(func(scan func(...any) error) error {
				var p pageRow
				if err := scan(&p.Path, &p.N, &p.E5, &p.Avg, &p.Max); err != nil {
					return err
				}
				*to = append(*to, p)
				return nil
			}, "SELECT path,SUM(n) AS c,SUM(e5) AS e,SUM(ms)/SUM(n) AS a,MAX(maxms) FROM traffic_page WHERE site=? AND day>=? GROUP BY path HAVING "+having+" ORDER BY "+order+" LIMIT 10", name, day)
		}
	}
	list(&pages, "1", "c DESC, path")
	list(&slow, "path<>'' AND a>=300", "a DESC, path")
	list(&failing, "e>0", "e DESC, path")
	if err == nil {
		err = a.Store.Rows(func(scan func(...any) error) error {
			var x ipRow
			if err := scan(&x.IP, &x.N); err != nil {
				return err
			}
			ips = append(ips, x)
			return nil
		}, "SELECT ip,SUM(n) AS c FROM traffic_ip WHERE site=? AND day>=? GROUP BY ip ORDER BY c DESC, ip LIMIT 10", name, day)
	}
	one := func(to *int64, q string, args ...any) {
		if err == nil {
			err = a.Store.DB.QueryRow(q, args...).Scan(to)
		}
	}
	one(&visitors, "SELECT COUNT(DISTINCT ip) FROM traffic_ip WHERE site=? AND day>=? AND ip<>''", name, day)
	one(&blocked, "SELECT COALESCE(SUM(n),0) FROM waf_hit WHERE site=? AND t>=? AND verdict<>'log'", name, since)
	one(&first, "SELECT COALESCE(MIN(t),0) FROM traffic WHERE site=?", name)
	if err != nil {
		core.WriteError(w, 500, "gagal membaca statistik")
		return
	}
	avg := int64(0)
	if sum.Req > 0 {
		avg = sum.MS / sum.Req
	}
	core.WriteJSON(w, 200, map[string]any{"on": logErr == nil, "days": n, "first": first, "requests": sum.Req, "visitors": visitors, "bytes": sum.Bytes, "e4": sum.E4, "e5": sum.E5,
		"avg_ms": avg, "blocked": blocked, "series": series, "pages": pages, "slow": slow, "failing": failing, "ips": ips})
}

type hitRow struct {
	Site    string `json:"site"`
	IP      string `json:"ip"` // "" = the addresses that no longer fitted
	Rule    string `json:"rule"`
	Verdict string `json:"verdict"`
	N       int64  `json:"n"`
	Last    int64  `json:"last"`
	Path    string `json:"path"`
	UA      string `json:"ua"`
}

type countRow struct {
	Name    string `json:"name"`
	Stopped int64  `json:"stopped"`
	Seen    int64  `json:"seen"` // only logged
}

// WAF: the settings of every site, the list of addresses, and what was seen.
func WAF(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	n, since, ok := days(w, r, a.Now())
	if !ok {
		return
	}
	res := a.RunLab([]string{"waf", "status", "--json"}, "")
	var cfg map[string]any
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &cfg) {
		core.WriteError(w, 502, "gagal membaca pengaturan WAF")
		return
	}
	_ = Collect(a)
	var err error
	group := func(col string, limit int) []countRow {
		out := []countRow{}
		if err == nil {
			err = a.Store.Rows(func(scan func(...any) error) error {
				var c countRow
				if err := scan(&c.Name, &c.Stopped, &c.Seen); err != nil {
					return err
				}
				out = append(out, c)
				return nil
			}, "SELECT "+col+",SUM(CASE WHEN verdict='log' THEN 0 ELSE n END),SUM(CASE WHEN verdict='log' THEN n ELSE 0 END) FROM waf_hit WHERE t>=? GROUP BY "+col+" ORDER BY SUM(n) DESC,"+col+" LIMIT ?", since, limit)
		}
		return out
	}
	rules, sites, ips := group("rule", 20), group("site", 200), group("ip", 20)
	recent := []hitRow{}
	if err == nil {
		err = a.Store.Rows(func(scan func(...any) error) error {
			var h hitRow
			if err := scan(&h.Site, &h.IP, &h.Rule, &h.Verdict, &h.N, &h.Last, &h.Path, &h.UA); err != nil {
				return err
			}
			recent = append(recent, h)
			return nil
		}, "SELECT site,ip,rule,verdict,n,last,path,ua FROM waf_hit WHERE t>=? ORDER BY last DESC LIMIT 200", since)
	}
	ipRules := listRules(cfg["ips"])
	if err == nil {
		err = describeIPs(a, cfg["ips"], since)
	}
	if err != nil {
		core.WriteError(w, 500, "gagal membaca statistik")
		return
	}
	core.WriteJSON(w, 200, map[string]any{"visitors": recentVisitors(a, ipRules), "days": n, "on": cfg["on"], "rates": cfg["rates"], "sites": cfg["sites"], "ips": cfg["ips"], "by_rule": rules, "by_site": sites, "by_ip": ips, "recent": recent})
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
	a.Record(w, ss, a.ClientIP(r), "waf_site", name, a.Mutate(args, ""))
}

func WAFIP(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Action, IP, Note string }
	if !core.DecodeJSON(w, r, &in) {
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
	if me, err := netip.ParseAddr(a.ClientIP(r)); err == nil && in.Action == "block" && net.Contains(me.Unmap()) {
		core.WriteError(w, 400, "itu alamat perangkat yang sedang Anda pakai")
		return
	}
	if len(in.Note) > 80 {
		core.WriteError(w, 400, "catatan maksimal 80 karakter")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"waf", "ip", in.Action, in.IP}
	if in.Note != "" {
		args = append(args, "--note="+in.Note)
	}
	a.Record(w, ss, a.ClientIP(r), "waf_ip", in.Action+" "+in.IP, a.Mutate(args, ""))
}
