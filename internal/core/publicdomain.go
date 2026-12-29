package core

import (
	"encoding/json"
	"errors"
	"regexp"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// The domain of the owner at Cloudflare, for public addresses that stay. `macpanel public domain` holds the logic; both the pages of a site and its webhook show
// parts of it, so reading and filtering are here.

var (
	// HostLabelRE: one name in front of the domain. The free certificate of Cloudflare covers one level only.
	HostLabelRE = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`)
	domainRE    = regexp.MustCompile(`^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$`)
	// The page where the owner lets this Mac use a domain. Any other address would send an admin who trusts the panel to a page of somebody else.
	domainLoginRE = regexp.MustCompile(`^https://dash\.cloudflare\.com/argotunnel\?[A-Za-z0-9%&=._~+/:-]+$`)
	loginLinkRE   = regexp.MustCompile(`(?i)https?://\S*(argotunnel|cloudflareaccess)\S*`)
)

const maxHostNames = 50 // in one list of the answer

// ValidDomain: a full domain name in lowercase, such as contoh.com.
func ValidDomain(s string) bool { return len(s) <= 253 && domainRE.MatchString(s) }

type PublicHost struct {
	Site  string `json:"site"`
	Host  string `json:"host"`
	URL   string `json:"url"`
	Since int64  `json:"since"`
	Ready bool   `json:"ready"`
}

// PublicDomain is the answer of `macpanel public domain status --json`.
type PublicDomain struct {
	Installed   bool     `json:"installed"`
	Domain      string   `json:"domain"`
	State       string   `json:"state"` // none, login, ready, broken
	Message     string   `json:"message"`
	Nameservers []string `json:"nameservers"`
	Login       struct {
		URL     string `json:"url"`
		Expires int64  `json:"expires"`
	} `json:"login"`
	Tunnel struct {
		Running   bool `json:"running"`
		Connected any  `json:"connected"` // true, false, or null = could not be read
	} `json:"tunnel"`
	Hook struct {
		On   bool   `json:"on"`
		Host string `json:"host"`
		URL  string `json:"url"`
	} `json:"hook"`
	Hosts    []PublicHost `json:"hosts"`
	Leftover []string     `json:"leftover"`
}

// Lenient decodes JSON in which one value can be of the wrong kind: that one stays empty and everything next to it is kept.
type Lenient[T any] struct{ V T }

func (l *Lenient[T]) UnmarshalJSON(b []byte) error {
	var kind *json.UnmarshalTypeError
	if err := json.Unmarshal(b, &l.V); err != nil && !errors.As(err, &kind) {
		return err
	}
	return nil
}

// NoLoginLink takes the login link of Cloudflare out of a text that is stored or shown: while it lasts, whoever opens it picks the account this Mac uses.
func NoLoginLink(s string) string { return loginLinkRE.ReplaceAllString(s, "[tautan disembunyikan]") }

// Clean limits what lab reported once more: a value that does not look right is emptied and the rest stays.
func (d *PublicDomain) Clean() {
	if !ValidDomain(d.Domain) {
		d.Domain = ""
	}
	switch d.State {
	case "none", "login", "ready", "broken":
	case "": // an older lab
		d.State = "none"
	default:
		d.State = "broken"
	}
	if d.Domain == "" && d.State != "none" {
		d.State = "broken"
	}
	d.Message = store.Clean(NoLoginLink(Scrub(d.Message)), 300)
	d.Nameservers = hostNames(d.Nameservers)
	d.Leftover = hostNames(d.Leftover)
	if len(d.Login.URL) > 2000 || !domainLoginRE.MatchString(d.Login.URL) {
		d.Login.URL = ""
	}
	d.Login.Expires = max(d.Login.Expires, 0)
	if _, known := d.Tunnel.Connected.(bool); !known {
		d.Tunnel.Connected = nil
	}
	if d.Hook.URL != d.address(&d.Hook.Host)+"/hook/" {
		d.Hook.URL = ""
	}
	hosts := []PublicHost{}
	for _, h := range d.Hosts {
		if !SiteRE.MatchString(h.Site) {
			continue
		}
		if h.URL != d.address(&h.Host) {
			h.URL = ""
		}
		hosts = append(hosts, h)
	}
	d.Hosts = hosts
}

// address: the web address of a name in front of the domain. A name that is not valid is emptied, and then there is no address.
func (d *PublicDomain) address(host *string) string {
	if !HostLabelRE.MatchString(*host) {
		*host = ""
	}
	if *host == "" || d.Domain == "" {
		return ""
	}
	return "https://" + *host + "." + d.Domain
}

func hostNames(in []string) []string {
	out := []string{}
	for _, n := range in {
		if n = strings.ToLower(strings.TrimSuffix(n, ".")); ValidDomain(n) && len(out) < maxHostNames {
			out = append(out, n)
		}
	}
	return out
}

// ReadPublicDomain asks lab. false = no usable answer.
func ReadPublicDomain(a *App, timeout time.Duration) (PublicDomain, bool) {
	var l Lenient[PublicDomain]
	if _, ok := a.LabData([]string{"public", "domain", "status", "--json"}, timeout, &l); !ok {
		return PublicDomain{}, false
	}
	l.V.Clean()
	return l.V, true
}
