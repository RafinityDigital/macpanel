package core

import (
	"encoding/json"
	"net/netip"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"
)

// The settings of `macpanel waf` and `macpanel public emergency` (server/nginx/guard/guard.json). Only the CLI writes them. They are read here because the
// counter of attacks (internal/traffic), the public page of a site and the alerts look at them every few seconds: too often for a process of its own.

// GuardLimits: how many signs of an attack within five minutes block an address. The CLI knows the same three.
var GuardLimits = []int{10, 20, 50}

const defaultGuardLimit = 20

// PublicSuffix is how the name of a site ends in the log when the request came in at its public address.
const PublicSuffix = ".public.invalid"

// What counts as a sign of an attack: six rules of the WAF, a page that the owner blocked, a failed login, and a page that does not exist.
const (
	SignPath    = "path"
	SignLogin   = "login"
	SignMissing = "missing"
)

var attackRules = []string{"scanner", "secret", "traversal", "sqli", "xss", "code"}

func AttackRule(s string) bool { return slices.Contains(attackRules, s) }

func IsSign(s string) bool {
	return AttackRule(s) || s == SignPath || s == SignLogin || s == SignMissing
}

// Ban is an address that was blocked by itself, for as long as Until says.
type Ban struct {
	IP    string   `json:"ip"`
	At    int64    `json:"at"`
	Until int64    `json:"until"`
	Again bool     `json:"again"`
	Why   string   `json:"why"`
	Sites []string `json:"sites"`
}

// Urgent is the emergency mode: Level "" = off, maint = every public address shows the maintenance page, cut = every tunnel is stopped.
type Urgent struct {
	Level string `json:"level"`
	At    int64  `json:"at"`
}

// Home is the IPv4 address that this home has on the internet, which is never blocked by itself while On. IP is "" when it is not known. Why: vpn, offline
// (Cloudflare could not be asked), or never (nobody was asked lately, because no site is open to the internet).
type Home struct {
	On  bool   `json:"on"`
	IP  string `json:"ip"`
	At  int64  `json:"at"` // when Cloudflare was asked
	Why string `json:"why"`
}

// homeLasts: after this without a new answer the address counts no more. The CLI goes by the same time.
const homeLasts = int64(time.Hour / time.Second)

func (h Home) clean(now int64) Home {
	ip, err := netip.ParseAddr(h.IP)
	known := err == nil && ip.Is4() && Outside(ip)
	switch {
	case !h.On:
		return Home{}
	case now-h.At >= homeLasts, h.At-now >= homeLasts, !known && h.Why != "vpn" && h.Why != "offline":
		return Home{On: true, Why: "never"}
	case known:
		h.Why = ""
	default:
		h.IP = ""
	}
	return h
}

type Guard struct {
	On      bool
	Limit   int
	Bans    []Ban
	Home    Home
	Urgent  Urgent
	OwnAuth map[string]bool // sites that ask for a password at their public address
}

// ReadGuard: the error is os.ErrNotExist when the WAF was never set up; any other error means that nothing is known now.
func ReadGuard(a *App) (Guard, error) {
	b, err := os.ReadFile(filepath.Join(a.NginxDir, "guard", "guard.json"))
	if err != nil {
		return Guard{}, err
	}
	var l Lenient[struct {
		Auto struct {
			On    *bool `json:"on"`
			Limit int   `json:"limit"`
			Bans  []Ban `json:"bans"`
			Home  struct {
				Home
				On *bool `json:"on"`
			} `json:"home"`
		} `json:"auto"`
		Urgent json.RawMessage `json:"urgent"`
		Public map[string]struct {
			Auth bool `json:"auth"`
		} `json:"public"`
	}]
	if err := json.Unmarshal(b, &l); err != nil {
		return Guard{}, err
	}
	// A file from before 1.14 has no "auto": it is on from the start.
	g := Guard{On: l.V.Auto.On == nil || *l.V.Auto.On, Limit: l.V.Auto.Limit, Urgent: urgentOf(l.V.Urgent), OwnAuth: map[string]bool{}}
	if !slices.Contains(GuardLimits, g.Limit) {
		g.Limit = defaultGuardLimit
	}
	g.Bans = CleanBans(l.V.Auto.Bans)
	home := l.V.Auto.Home
	home.Home.On = home.On == nil || *home.On
	g.Home = home.clean(a.Now().Unix())
	for name, p := range l.V.Public {
		if SiteRE.MatchString(name) && p.Auth {
			g.OwnAuth[name] = true
		}
	}
	return g, nil
}

// urgentOf: a level that cannot be read counts as the strictest one, as it does for the CLI. Saying "all is normal" while the sites are cut off is the worse
// mistake.
func urgentOf(raw json.RawMessage) Urgent {
	var u Urgent
	if len(raw) == 0 || string(raw) == "null" {
		return u
	}
	if json.Unmarshal(raw, &u) != nil {
		return Urgent{Level: "cut"}
	}
	return u.Clean()
}

func (u Urgent) Clean() Urgent {
	if u.Level != "" && u.Level != "maint" {
		u.Level = "cut"
	}
	u.At = max(u.At, 0)
	return u
}

// CleanBans keeps the entries with a usable address, written the one way that the panel uses.
func CleanBans(in []Ban) []Ban {
	out := []Ban{}
	for _, b := range in {
		if b.IP = BanKey(b.IP); b.IP == "" {
			continue
		}
		b.Sites = slices.DeleteFunc(slices.Clone(b.Sites), func(n string) bool { return !SiteRE.MatchString(n) })
		if b.Sites == nil {
			b.Sites = []string{}
		}
		if !IsSign(b.Why) {
			b.Why = ""
		}
		out = append(out, b)
	}
	return out
}

// BanKey: an IPv4 address alone, or a range of IPv6 addresses no larger than /64. "" when it is neither.
func BanKey(s string) string {
	if ip, err := netip.ParseAddr(s); err == nil && ip.Zone() == "" {
		return ip.Unmap().String()
	}
	p, err := netip.ParsePrefix(s)
	switch {
	case err != nil, p.Addr().Is4In6():
		return ""
	case p.IsSingleIP():
		return p.Addr().String()
	case p.Addr().Is4(), p.Bits() < 64:
		return ""
	}
	return p.Masked().String()
}

// VisitorKey: what is counted and blocked as one visitor. A home or a server has a whole /64 of IPv6 addresses and can use another one for every request.
func VisitorKey(ip netip.Addr) string {
	ip = ip.Unmap().WithZone("")
	if ip.Is4() {
		return ip.String()
	}
	p, _ := ip.Prefix(64)
	return p.String()
}

// Outside: an address of the internet. This Mac, private networks and Tailscale are never blocked by themselves; the CLI refuses them once more. It also refuses
// the address of the home on the internet, which looks like any other one here.
func Outside(ip netip.Addr) bool {
	ip = ip.Unmap()
	return ip.IsGlobalUnicast() && !ip.IsPrivate() && !IsTailnetIP(ip.String())
}

// PublicState is what `macpanel public` keeps about a site that is open to the internet, at a random address or at one that stays (Kind fixed).
type PublicState struct {
	Name    string `json:"-"`
	Kind    string `json:"kind"`
	URL     string `json:"url"`
	Started int64  `json:"started"`
	Expires *int64 `json:"expires"` // 0 = no time limit
	Paused  bool   `json:"paused"`
}

// PublicStates reads its files: often enough looked at to be worth no process of its own.
func PublicStates(a *App) []PublicState {
	files, _ := filepath.Glob(filepath.Join(a.Home, ".config/macminiops/public/*.json"))
	out := []PublicState{}
	for _, f := range files {
		st := PublicState{Name: strings.TrimSuffix(filepath.Base(f), ".json")}
		if b, err := os.ReadFile(f); err == nil && SiteRE.MatchString(st.Name) && json.Unmarshal(b, &st) == nil && st.Expires != nil {
			out = append(out, st)
		}
	}
	return out
}

// PublicOpen: whether any site can be reached from the internet now, as far as those files know.
func PublicOpen(a *App) bool {
	now := a.Now().Unix()
	return slices.ContainsFunc(PublicStates(a), func(s PublicState) bool { return !s.Paused && (*s.Expires == 0 || *s.Expires > now) })
}

// LabWhy: the sentence that the CLI gave for a refusal, or "" when it gave none or one that is too long to show.
func LabWhy(reason string) string {
	if why := LastRefusal(reason); len(why) <= 300 {
		return why
	}
	return ""
}
