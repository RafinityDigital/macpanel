package sites

import (
	"net/http"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Public addresses that stay, on the domain of the owner at Cloudflare (`macpanel public domain`). For an admin in the browser only: no operator and no API token.
// These steps wait for Cloudflare, so they get more time than a local action.
const (
	domainRead   = 30 * time.Second
	domainSet    = 90 * time.Second
	domainLogin  = 70 * time.Second // until cloudflared prints its link; waiting for the owner happens in the background
	domainOpen   = 4 * time.Minute  // lab itself waits up to 100 seconds for another command, and then for the DNS record and the tunnel
	domainRemove = 5 * time.Minute  // closes every address and removes its DNS record, one by one
)

// DomainGet: GET /api/public/domain.
func DomainGet(a *core.App, w http.ResponseWriter, _ *http.Request, ss *store.Session) {
	d, ok := core.ReadPublicDomain(a, domainRead)
	if !ok {
		core.WriteError(w, 502, "gagal membaca status domain publik")
		return
	}
	if ss.Role != store.RoleAdmin { // whoever opens this link decides which Cloudflare account this Mac uses
		d.Login.URL = ""
	}
	core.WriteJSON(w, 200, d)
}

// locked runs one lab command under the job lock, like PublicOn. The job keeps what it prints, so the login link is taken out.
func locked(a *core.App, limit time.Duration, args ...string) core.Result {
	if !a.LockQuick() {
		return core.Busy()
	}
	defer a.Mu.Unlock()
	res := a.RunLabTimeout(args, "", limit)
	res.Out = core.NoLoginLink(res.Out)
	return res
}

// DomainSet: POST /api/public/domain {domain}. lab checks that the domain is at Cloudflare; when it is not, nothing is stored.
func DomainSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Domain string }
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if !core.ValidDomain(in.Domain) {
		core.WriteError(w, 400, "nama domain tidak valid; tulis seperti contoh.com, tanpa https:// dan garis miring")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "public_domain_set", in.Domain, locked(a, domainSet, "public", "domain", "set", in.Domain))
}

// DomainLogin: POST /api/public/domain/login {}. The link reaches the page through DomainGet only; the job and the audit trail never hold it.
func DomainLogin(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) || !a.RequireStepUp(w, ss) {
		return
	}
	res := locked(a, domainLogin, "public", "domain", "login")
	if res.Code == 0 {
		res.Out = "" // it is about the link
	}
	a.Record(w, ss, a.ClientIP(r), "public_domain_login", "", res)
}

// DomainRemove: POST /api/public/domain/remove {confirm}. Closes every permanent address and the webhook, and forgets the Cloudflare account.
func DomainRemove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Confirm string }
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if in.Confirm != "" && !core.ValidDomain(in.Confirm) {
		core.WriteError(w, 400, "ketik ulang nama domain untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	d, ok := core.ReadPublicDomain(a, domainRead)
	if !ok {
		core.WriteError(w, 502, "gagal membaca status domain publik")
		return
	}
	// When the settings are damaged there is no name to retype, and removing them is the only way out.
	if d.Domain != in.Confirm || d.State == "none" {
		core.WriteError(w, 400, "ketik ulang nama domain untuk konfirmasi")
		return
	}
	a.Record(w, ss, a.ClientIP(r), "public_domain_remove", in.Confirm, locked(a, domainRemove, "public", "domain", "remove", "--yes"))
}

// PublicHook: POST /api/public/hook {on, ack}. Lets GitHub reach the webhook receiver, and nothing else of the panel. Closing it needs no password.
func PublicHook(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		On  bool
		Ack bool
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if !in.On {
		a.Record(w, ss, a.ClientIP(r), "public_hook_off", "", locked(a, domainOpen, "public", "hook", "off"))
		return
	}
	if !in.Ack {
		core.WriteError(w, 400, "centang konfirmasi: alamat webhook akan terjangkau dari internet")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "public_hook_on", "", locked(a, domainOpen, "public", "hook", "on"))
}

// PublicFixed: POST /api/sites/{name}/public/fixed {host, ack, isolate}. Opens the site at https://<host>.<domain> until it is closed.
func PublicFixed(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct {
		Host     string
		Ack      bool
		RealData bool `json:"real_data"`
		Isolate  *bool
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if !core.HostLabelRE.MatchString(in.Host) {
		core.WriteError(w, 400, "nama depan: huruf kecil, angka, dan tanda hubung, tanpa titik, maksimal 63 karakter")
		return
	}
	if !in.Ack {
		core.WriteError(w, 400, "centang konfirmasi: situs ini akan terjangkau dari internet")
		return
	}
	if !realDataOK(a, w, name, in.RealData) {
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	limit, detail, args := withIsolation(in.Isolate, domainOpen, name+" host="+in.Host, "public", "fixed", name, "--host", in.Host)
	a.Record(w, ss, a.ClientIP(r), "public_fixed", detail, locked(a, limit, args...))
}

// fixedURL: the address of a site on the domain of the owner, as it may be shown and sent.
func fixedURL(u string) bool {
	host, https := strings.CutPrefix(u, "https://")
	return https && strings.Count(host, ".") >= 2 && core.ValidDomain(host)
}
