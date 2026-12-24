package warp

import (
	"net/http"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// DohProviders dijaga tes agar sama dengan cli/labcli/securedns.py PROVIDERS. Hanya nama ini yang boleh sampai ke lab.
var DohProviders = []string{"cloudflare", "quad9", "google"}

func dohProvider(p string) bool {
	for _, s := range DohProviders {
		if p == s {
			return true
		}
	}
	return false
}

// DohStatus: rantai DNS terenkripsi (dnscrypt-proxy -> dnsmasq -> DNS sistem) dan DNS tiap layanan jaringan.
func DohStatus(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"doh", "status"}, 30*time.Second, "gagal membaca status DNS terenkripsi")
}

// DohTest membandingkan resolver yang terlihat situs luar: DNS biasa vs DoH (berbeda = DNS dicegat operator).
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

// DohOn memasang dan menyalakan DNS terenkripsi. Satu-satunya langkah sudo (mulai ulang dnsmasq) memakai password dari stdin.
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

// DohOff mengembalikan DNS sistem ke semula. Tanpa sudo dan tanpa password: menyalakan kembali internet tidak boleh dihalangi.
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
