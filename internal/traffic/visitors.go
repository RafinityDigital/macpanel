package traffic

import (
	"bytes"
	"encoding/json"
	"io"
	"net/netip"
	"os"
	"slices"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// The addresses that really came by, straight from the end of the log. Someone who blocks an address has to see it here: the one that a "what is my IP" page
// shows is often another one (IPv4 there, IPv6 on the site), and through Tailscale it is the address of the device.

const (
	tailBytes   = 2 << 20
	maxVisitors = 100
)

type visitor struct {
	IP    string   `json:"ip"`
	Sites []string `json:"sites"`
	N     int64    `json:"n"`
	Last  int64    `json:"last"`
	UA    string   `json:"ua"`
	Act   string   `json:"act"` // what the IP list says about it: deny, allow, or ""
}

type rule struct {
	net  netip.Prefix
	deny bool
}

// listRules reads the IP list as `lab waf status` gives it.
func listRules(ips any) []rule {
	list, _ := ips.([]any)
	out := []rule{}
	for _, x := range list {
		m, _ := x.(map[string]any)
		s, _ := m["ip"].(string)
		p, err := netip.ParsePrefix(s)
		if ip, e := netip.ParseAddr(s); e == nil {
			p, err = netip.PrefixFrom(ip, ip.BitLen()), nil
		}
		if err == nil {
			out = append(out, rule{p, m["act"] != "allow"})
		}
	}
	return out
}

// verdict: like nginx, the narrowest range that holds the address decides.
func verdict(rules []rule, s string) string {
	ip, err := netip.ParseAddr(s)
	best, act := -1, ""
	for _, r := range rules {
		if err == nil && r.net.Bits() > best && r.net.Contains(ip.Unmap()) {
			best, act = r.net.Bits(), map[bool]string{true: "deny", false: "allow"}[r.deny]
		}
	}
	return act
}

func recentVisitors(a *core.App, rules []rule) []visitor {
	out := []visitor{}
	f, err := os.Open(LogFile(a))
	if err != nil {
		return out
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil {
		return out
	}
	at := max(0, fi.Size()-tailBytes)
	raw, err := io.ReadAll(io.NewSectionReader(f, at, tailBytes))
	if err != nil {
		return out
	}
	if at > 0 { // the first line is only a part of one
		_, raw, _ = bytes.Cut(raw, []byte{'\n'})
	}
	since, by := a.Now().Add(-24*time.Hour).Unix(), map[string]*visitor{}
	for l := range bytes.SplitSeq(raw, []byte{'\n'}) {
		var x line
		if json.Unmarshal(l, &x) != nil || int64(x.T) < since {
			continue
		}
		site, _, _ := strings.Cut(x.Host, ".")
		ip, err := netip.ParseAddr(x.IP)
		if err != nil || !core.SiteRE.MatchString(site) {
			continue
		}
		s := ip.Unmap().String()
		v := by[s]
		if v == nil {
			v = &visitor{IP: s}
			by[s] = v
		}
		v.N++
		v.Last, v.UA = int64(x.T), clip(x.A, 160)
		if !slices.Contains(v.Sites, site) {
			v.Sites = append(v.Sites, site)
		}
	}
	for _, v := range by {
		slices.Sort(v.Sites)
		v.Act = verdict(rules, v.IP)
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

// describeIPs adds to every entry of the IP list whether it ever met a visitor: a blocked address that nobody uses looks the same as one that works.
func describeIPs(a *core.App, cfg any, since int64) error {
	list, _ := cfg.([]any)
	if len(list) == 0 {
		return nil
	}
	type met struct{ n, last int64 }
	stopped, seen := map[string]met{}, []string{}
	err := a.Store.Rows(func(scan func(...any) error) error {
		var ip string
		var m met
		if err := scan(&ip, &m.n, &m.last); err != nil {
			return err
		}
		stopped[ip] = m
		return nil
	}, "SELECT ip,SUM(n),MAX(last) FROM waf_hit WHERE rule='ip' AND ip<>'' AND t>=? GROUP BY ip", since)
	if err == nil {
		err = a.Store.Rows(func(scan func(...any) error) error {
			var ip string
			if err := scan(&ip); err != nil {
				return err
			}
			seen = append(seen, ip)
			return nil
		}, "SELECT DISTINCT ip FROM traffic_ip WHERE ip<>''")
	}
	for _, x := range list {
		m, _ := x.(map[string]any)
		r := listRules([]any{x})
		if m == nil || len(r) == 0 {
			continue
		}
		in := func(s string) bool {
			ip, err := netip.ParseAddr(s)
			return err == nil && r[0].net.Contains(ip.Unmap())
		}
		var sum met
		for ip, v := range stopped {
			if in(ip) {
				sum.n, sum.last = sum.n+v.n, max(sum.last, v.last)
			}
		}
		m["stopped"], m["last"], m["seen"] = sum.n, sum.last, sum.n > 0 || slices.ContainsFunc(seen, in)
	}
	return err
}
