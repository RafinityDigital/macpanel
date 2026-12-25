package warp

import (
	"net/http"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// DohProviders is kept the same as cli/labcli/securedns.py PROVIDERS by a test. Only these names may reach lab.
var DohProviders = []string{"cloudflare", "quad9", "google"}

func dohProvider(p string) bool {
	for _, s := range DohProviders {
		if p == s {
			return true
		}
	}
	return false
}

// DohStatus: the encrypted DNS chain (dnscrypt-proxy -> dnsmasq -> system DNS) and the DNS of every network service.
func DohStatus(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"doh", "status"}, 30*time.Second, "gagal membaca status DNS terenkripsi")
}

// DohTest compares the resolver that an outside site sees: plain DNS vs DoH (different = the ISP intercepts DNS).
func DohTest(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	var in struct {
		Provider string `json:"provider"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	args := []string{"doh", "test"}
	if in.Provider != "" {
		if !dohProvider(in.Provider) {
			core.WriteError(w, 400, "penyedia tidak dikenal")
			return
		}
		args = append(args, "--provider", in.Provider)
	}
	core.LabJSON(a, w, args, 60*time.Second, "gagal menguji DNS terenkripsi")
}

// DohOn installs and turns on encrypted DNS. The only sudo step (restarting dnsmasq) uses the password from stdin.
func DohOn(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Password string `json:"password"`
		Provider string `json:"provider"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !dohProvider(in.Provider) {
		core.WriteError(w, 400, "penyedia tidak dikenal")
		return
	}
	defer lockBoth(a, dohMu(a))()
	runSudo(a, w, r, ss, "doh_on", []string{"doh", "on", "--provider", in.Provider, "--password-stdin"}, in.Password, 720*time.Second)
	in.Password = ""
}

// DohOff puts the system DNS back the way it was. No sudo and no password: nothing may stand in the way of getting the internet back.
func DohOff(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "doh_off", "-", release(a, dohMu(a), []string{"doh", "off"}))
}
