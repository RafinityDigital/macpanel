package domain

import (
	"net/http"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// LockStatus: whether root runs dnsmasq from locked files or still from the Homebrew folder, what it answers, and whether it needs an update (read only).
func LockStatus(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"dns", "status"}, 30*time.Second, "gagal membaca keadaan dnsmasq")
}

// Lock moves dnsmasq to files owned by root, or updates its copy. An empty Reach keeps answering whoever is answered now.
func Lock(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Password string `json:"password"`
		Reach    string `json:"reach"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	args := []string{"dns", "lock", "--password-stdin"}
	switch in.Reach {
	case "":
	case "tailnet", "local":
		args = append(args, "--"+in.Reach)
	default:
		core.WriteError(w, 400, "pilihan tidak dikenal")
		return
	}
	dnsAction(a, w, r, ss, "dns_lock", args, in.Password)
	in.Password = ""
}

// Unlock brings the Homebrew dnsmasq service back.
func Unlock(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Password string `json:"password"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	dnsAction(a, w, r, ss, "dns_unlock", []string{"dns", "unlock", "--password-stdin"}, in.Password)
	in.Password = ""
}

func dnsAction(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, audit string, args []string, password string) {
	if !a.LockOr409(w) { // changing the suffix and encrypted DNS write the same configuration
		return
	}
	defer a.Mu.Unlock()
	a.RunSudo(w, r, ss, audit, args, password, 300*time.Second)
}
