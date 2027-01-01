package traffic

import (
	"net/netip"
	"net/url"
	"path"
	"regexp"
	"slices"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// The addresses that really came by, straight from the end of the log. Someone who blocks an address has to see it here: the one that a "what is my IP" page
// shows is often another one (IPv4 there, IPv6 on the site), and through Tailscale it is the address of the device.

const (
	tailBytes   = 2 << 20
	maxCopy     = 4 << 20 // bytes, packed
	maxVisitors = 100
	maxRecent   = 100
)

type visitor struct {
	IP    string   `json:"ip"`
	Sites []string `json:"sites"`
	N     int64    `json:"n"`
	Last  int64    `json:"last"`
	UA    string   `json:"ua"`
	Act   string   `json:"act"`  // what the IP list says about it on the sites that it opened: deny, allow, mixed, or ""
	List  bool     `json:"list"` // refused, because it is on a list of known bad addresses

	Country string `json:"cc"`
}

type rule struct {
	net   netip.Prefix
	deny  bool
	sites []string
}

// listRules reads the IP list as `macpanel waf status` gives it.
func listRules(ips any) []rule {
	out := []rule{}
	for _, m := range entries(ips) {
		s, _ := m["ip"].(string)
		p, err := netip.ParsePrefix(s)
		if ip, e := netip.ParseAddr(s); e == nil {
			p, err = netip.PrefixFrom(ip, ip.BitLen()), nil
		}
		if err == nil {
			out = append(out, rule{p, m["act"] != "allow", names(m["sites"])})
		}
	}
	return out
}

// verdict decides like nginx: an entry for the site goes before one for all sites, and then the narrowest range that holds the address. The mode of a site
// makes no difference: it is about the rules, not about the list. With several sites it says deny or allow only when that is so on all of them, mixed when each
// of them has a decision but not the same one, and nothing when one of them has none: there it can still be blocked.
func verdict(rules []rule, s string, sites []string) string {
	ip, err := netip.ParseAddr(s)
	if err != nil {
		return ""
	}
	all := ""
	for i, site := range sites {
		best, act := -1, ""
		for _, r := range rules {
			own := slices.Contains(r.sites, site)
			if !own && len(r.sites) > 0 || !r.net.Contains(ip.Unmap()) {
				continue
			}
			rank := r.net.Bits()
			if own {
				rank += 1000
			}
			if rank > best {
				best, act = rank, map[bool]string{true: "deny", false: "allow"}[r.deny]
			}
		}
		switch {
		case act == "":
			return ""
		case i == 0:
			all = act
		case act != all:
			all = "mixed"
		}
	}
	return all
}

func recentVisitors(a *core.App, rules []rule) []visitor {
	since, by := a.Now().Add(-24*time.Hour).Unix(), map[string]*visitor{}
	tail(a, func(l *line, site string) {
		if int64(l.T) < since {
			return
		}
		v := by[l.IP]
		if v == nil {
			v = &visitor{IP: l.IP}
			by[l.IP] = v
		}
		if l.held() {
			v.N += checkSample
		} else {
			v.N++
		}
		v.Last, v.UA, v.Country, v.List = int64(l.T), clip(l.A, 160), l.C, l.V == "list"
		if !slices.Contains(v.Sites, site) {
			v.Sites = append(v.Sites, site)
		}
	})
	out, off := []visitor{}, listsOff(a)
	for _, v := range by {
		slices.Sort(v.Sites)
		v.List = v.List && !off
		v.Act = verdict(rules, v.IP, v.Sites)
		out = append(out, *v)
	}
	slices.SortFunc(out, func(x, y visitor) int {
		if x.Last != y.Last {
			return int(y.Last - x.Last)
		}
		return strings.Compare(x.IP, y.IP)
	})
	return out[:min(len(out), maxVisitors)]
}

// describe adds to every entry of the lists what it refused, and to an address whether it was ever seen: a blocked address that nobody uses looks the same as
// one that works.
func describe(q *reader, cfg map[string]any, since int64) {
	type hit struct {
		site, ip, rule, path, ua, cc string
		n, last                      int64
	}
	hits, seen := []hit{}, map[string][]string{}
	q.rows(func(scan func(...any) error) error {
		var h hit
		if err := scan(&h.site, &h.ip, &h.rule, &h.path, &h.ua, &h.cc, &h.n, &h.last); err != nil {
			return err
		}
		hits = append(hits, h)
		return nil
	}, "SELECT site,ip,rule,path,ua,cc,n,last FROM waf_hit WHERE rule IN ('ip','ua','path','country') AND t>=?", since)
	q.rows(func(scan func(...any) error) error {
		var site, ip string
		if err := scan(&site, &ip); err != nil {
			return err
		}
		seen[ip] = append(seen[ip], site)
		return nil
	}, "SELECT DISTINCT site,ip FROM traffic_ip WHERE ip<>''")
	sum := func(m map[string]any, rule string, match func(hit) bool) int64 {
		var n, last int64
		sites := names(m["sites"])
		for _, h := range hits {
			if h.rule == rule && (len(sites) == 0 || slices.Contains(sites, h.site)) && match(h) {
				n, last = n+h.n, max(last, h.last)
			}
		}
		m["stopped"], m["last"] = n, last
		return n
	}
	for _, x := range entries(cfg["ips"]) {
		r := listRules([]any{x})
		if len(r) == 0 {
			continue
		}
		in := func(s string) bool {
			ip, err := netip.ParseAddr(s)
			return err == nil && r[0].net.Contains(ip.Unmap())
		}
		met := sum(x, "ip", func(h hit) bool { return in(h.ip) }) > 0
		for ip, at := range seen {
			met = met || in(ip) && (len(r[0].sites) == 0 || slices.ContainsFunc(at, func(s string) bool { return slices.Contains(r[0].sites, s) }))
		}
		x["seen"] = met
	}
	for _, x := range entries(cfg["blocks"]) {
		value, _ := x["value"].(string)
		switch kind, _ := x["kind"].(string); {
		case x["act"] == "only": // what it refused belongs to the whole list, not to one country
		case kind == "ua":
			sum(x, kind, func(h hit) bool { return strings.Contains(strings.ToLower(h.ua), strings.ToLower(value)) })
		case kind == "country":
			sum(x, kind, func(h hit) bool { return h.cc == value })
		case kind == "path":
			parts := strings.Split(value, "*")
			for i, p := range parts {
				parts[i] = regexp.QuoteMeta(decoded(p))
			}
			re, err := regexp.Compile("(?is)^(?:/index\\.php)?" + strings.Join(parts, ".*") + "(?:/|$)")
			if err == nil {
				sum(x, kind, func(h hit) bool { return re.MatchString(plain(h.path)) })
			}
		}
	}
}

// plain: the page of a stored hit ("GET /%61dmin?x=1") the way nginx compared it.
func plain(s string) string {
	_, u, _ := strings.Cut(s, " ")
	u, _, _ = strings.Cut(u, "?")
	return path.Clean("/" + decoded(u))
}

// decoded: /a%20b, as a browser shows and copies it, is /a b for nginx. The same in cli/labcli/waf.py.
func decoded(u string) string {
	if d, err := url.PathUnescape(u); err == nil && utf8.ValidString(d) {
		return d
	}
	return u
}

func entries(v any) []map[string]any {
	list, _ := v.([]any)
	out := []map[string]any{}
	for _, x := range list {
		if m, ok := x.(map[string]any); ok {
			out = append(out, m)
		}
	}
	return out
}

func names(v any) []string {
	list, _ := v.([]any)
	out := []string{}
	for _, x := range list {
		if s, ok := x.(string); ok {
			out = append(out, s)
		}
	}
	return out
}
