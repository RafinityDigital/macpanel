// Package domain: the global setting for the local domain suffix (.lab, .test, ...). The logic is in `macpanel domain`; only input validation, step-up, and the
// actions that need the sudo password (dnsmasq and /etc/resolver) are here.
package domain

import (
	"net/http"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Status: the current suffix, the sites that will change with it, DNS, the certificate, and references that need attention (read-only).
func Status(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"domain", "status"}, 60*time.Second, "gagal membaca status domain lokal")
}

type tldIn struct {
	TLD        string `json:"tld"`
	Password   string `json:"password"`
	AcceptRisk bool   `json:"accept_risk"`
	Confirm    string `json:"confirm"`
}

func validTLD(w http.ResponseWriter, t string) bool {
	if len(t) > 40 || !core.TLDRe.MatchString(t) {
		core.WriteError(w, 400, "akhiran domain tidak sah (huruf kecil, angka, tanda hubung; maksimal tiga bagian)")
		return false
	}
	return true
}

// Check checks a candidate suffix and shows the plan (site names before and after). Changes nothing.
func Check(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	var in tldIn
	if !core.DecodeJSON(w, r, &in) || !validTLD(w, in.TLD) {
		return
	}
	core.LabJSON(a, w, []string{"domain", "check", in.TLD}, 60*time.Second, "gagal memeriksa akhiran domain")
}

// Set changes the suffix. The old names are still served side by side until Finish. Required: step-up, the sudo password, and typing the new suffix again.
func Set(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in tldIn
	if !core.DecodeJSON(w, r, &in) || !validTLD(w, in.TLD) {
		return
	}
	if in.Confirm != in.TLD {
		core.WriteError(w, 400, "konfirmasi harus sama dengan akhiran baru")
		return
	}
	args := []string{"domain", "set", in.TLD, "--password-stdin"}
	if in.AcceptRisk {
		args = append(args, "--accept-risk")
	}
	if !a.LockOr409(w) { // one mutating action at a time
		return
	}
	defer a.Mu.Unlock()
	a.RunSudo(w, r, ss, "domain_set", args, in.Password, 300*time.Second)
	in.Password = ""
}

// Finish turns off the old names once all devices use the new suffix.
func Finish(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	simple(a, w, r, ss, "finish", "domain_finish")
}

// Rollback undoes a migration that is not finished yet and restores the backup.
func Rollback(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	simple(a, w, r, ss, "rollback", "domain_rollback")
}

func simple(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, act, audit string) {
	var in tldIn
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !a.LockOr409(w) {
		return
	}
	defer a.Mu.Unlock()
	a.RunSudo(w, r, ss, audit, []string{"domain", act, "--password-stdin"}, in.Password, 300*time.Second)
	in.Password = ""
}
