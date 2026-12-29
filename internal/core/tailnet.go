package core

import (
	"encoding/json"
	"net"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// Devices in the tailnet, from `macpanel tailscale devices`. Used to give names to the IPs of sessions/logins and for the list of devices that may open the panel.
// Read-only; the result is kept for a short time so that pages and alerts do not run lab on every request.

type TailDevice struct {
	Name   string   `json:"name"`
	DNS    string   `json:"dns"`
	OS     string   `json:"os"`
	IPs    []string `json:"ips"`
	Online bool     `json:"online"`
	Self   bool     `json:"self"`
}

type TailnetSnap struct {
	Devices []TailDevice
	Err     string // empty = read successfully
	Missing bool   // Tailscale is not installed: no error that will pass, so a page must not say "try again later"
}

// TailnetTTL: the maximum age of the device list before it is read again.
const TailnetTTL = 60 * time.Second

const maxTailDevices = 200

var tailV4, tailV6 = mustCIDR("100.64.0.0/10"), mustCIDR("fd7a:115c:a1e0::/48")

func mustCIDR(s string) *net.IPNet {
	_, n, err := net.ParseCIDR(s)
	if err != nil {
		panic(err)
	}
	return n
}

// IsTailnetIP: an address in the Tailscale range (100.64.0.0/10 or fd7a:115c:a1e0::/48).
func IsTailnetIP(s string) bool {
	ip := net.ParseIP(s)
	return ip != nil && (tailV4.Contains(ip) || tailV6.Contains(ip))
}

// IsTailnetNet: a CIDR that lies completely within the Tailscale range.
func IsTailnetNet(s string) bool {
	ip, n, err := net.ParseCIDR(s)
	if err != nil {
		return false
	}
	ones, _ := n.Mask.Size()
	if ip.To4() != nil {
		return tailV4.Contains(ip) && ones >= 10
	}
	return tailV6.Contains(ip) && ones >= 48
}

type tailState struct {
	mu   sync.Mutex
	snap TailnetSnap
	at   time.Time
}

// Tailnet returns the list of tailnet devices (at most TailnetTTL old).
func Tailnet(a *App) TailnetSnap {
	st := Local[tailState](a, "tailnet")
	st.mu.Lock()
	defer st.mu.Unlock()
	if st.at.IsZero() || a.Now().Sub(st.at) > TailnetTTL || a.Now().Before(st.at) {
		st.snap, st.at = readTailnet(a), a.Now()
	}
	return st.snap
}

// ForgetTailnet drops the cache (for tests, or after a change that needs fresh data).
func ForgetTailnet(a *App) {
	st := Local[tailState](a, "tailnet")
	st.mu.Lock()
	st.at = time.Time{}
	st.mu.Unlock()
}

func readTailnet(a *App) TailnetSnap {
	res := a.RunLabTimeout([]string{"tailscale", "devices"}, "", 15*time.Second)
	if res.Code != 0 {
		return TailnetSnap{Err: "daftar perangkat Tailscale tidak terbaca"}
	}
	var in struct {
		Devices []TailDevice `json:"devices"`
		Error   *string      `json:"error"`
		Missing bool         `json:"missing"`
	}
	if err := json.Unmarshal([]byte(res.Out), &in); err != nil {
		return TailnetSnap{Err: "keluaran daftar perangkat Tailscale tidak dikenal"}
	}
	if in.Error != nil && *in.Error != "" {
		return TailnetSnap{Err: store.Clean(*in.Error, 120), Missing: in.Missing}
	}
	return TailnetSnap{Devices: cleanDevices(in.Devices)}
}

// cleanDevices limits the values from lab before they are used in the nginx config or sent to the browser.
func cleanDevices(in []TailDevice) []TailDevice {
	out := []TailDevice{}
	for _, d := range in {
		if len(out) >= maxTailDevices {
			break
		}
		ips := []string{}
		for _, ip := range d.IPs {
			if p := net.ParseIP(ip); p != nil && IsTailnetIP(ip) && len(ips) < 4 {
				ips = append(ips, p.String())
			}
		}
		if len(ips) == 0 {
			continue
		}
		name, dns := SafeName(d.Name, 63), SafeName(strings.TrimSuffix(d.DNS, "."), 120)
		// iOS reports the HostName "localhost"; the MagicDNS name (first label) is more meaningful.
		if label, _, _ := strings.Cut(dns, "."); label != "" && (name == "" || strings.EqualFold(name, "localhost")) {
			name = label
		}
		if name == "" {
			name = ips[0]
		}
		out = append(out, TailDevice{Name: name, DNS: dns, OS: SafeName(d.OS, 20), IPs: ips, Online: d.Online, Self: d.Self})
	}
	return out
}

// SafeName keeps letters, digits, spaces, dots, underscores, and hyphens (safe for config comments and the UI).
func SafeName(s string, n int) string {
	var b strings.Builder
	for _, r := range s {
		if r < 128 && (r == ' ' || r == '.' || r == '_' || r == '-' || (r >= '0' && r <= '9') || (r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z')) {
			b.WriteRune(r)
		}
	}
	o := strings.TrimSpace(b.String())
	if len(o) > n {
		o = o[:n]
	}
	return o
}

// DeviceOf finds the device that owns the IP; nil when it is not a known tailnet IP.
func (s TailnetSnap) DeviceOf(ip string) *TailDevice {
	p := net.ParseIP(ip)
	if p == nil {
		return nil
	}
	for i := range s.Devices {
		for _, x := range s.Devices[i].IPs {
			if q := net.ParseIP(x); q != nil && q.Equal(p) {
				return &s.Devices[i]
			}
		}
	}
	return nil
}

// NameOf: the tailnet device name for an IP, or "" when it is not known.
func (s TailnetSnap) NameOf(ip string) string {
	if d := s.DeviceOf(ip); d != nil {
		return d.Name
	}
	return ""
}
