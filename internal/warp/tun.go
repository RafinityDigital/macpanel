package warp

import (
	"encoding/json"
	"net/http"
	"os"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// "All apps" coverage (TUN). The panel stays without root: its actions are only requests through `macpanel tun` to a root service that the owner installed. That
// service enforces the time limit of the trial and puts the network back, so this works even when the panel is down.

// TunStatusFile is written by the root service and only read here. A variable, so that tests do not read the file of this machine.
var TunStatusFile = "/Library/MacPanelTun/box/status.json"

func TunStatus(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"tun", "status"}, 30*time.Second, "gagal membaca keadaan cakupan Semua aplikasi")
}

// TunSetup and TunRemove install or remove its root service. The password goes through the stdin of `lab`, with the same attempt limiter as the firewall.
func TunSetup(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	tunSudo(a, w, r, ss, "setup", 720*time.Second) // may download the official mihomo package, then turns back on what was on before
}

func TunRemove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	tunSudo(a, w, r, ss, "remove", 120*time.Second)
}

func tunSudo(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, act string, timeout time.Duration) {
	var in struct {
		Password string `json:"password"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	a.Mu.Lock()
	defer a.Mu.Unlock()
	runSudo(a, w, r, ss, "tun_"+act, []string{"tun", act, "--password-stdin"}, in.Password, timeout)
}

// TunAction: trial and keep need step-up. off does not: putting the network back must not be held up by a password field.
func TunAction(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	act := r.PathValue("action")
	if act != "trial" && act != "keep" && act != "off" {
		core.WriteError(w, 400, "aksi cakupan Semua aplikasi tidak valid")
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if act != "off" && !a.RequireStepUp(w, ss) {
		return
	}
	if act != "off" { // off does not queue: a restore or an update that runs for hours must not hold up putting the network back
		a.Mu.Lock()
		defer a.Mu.Unlock()
	}
	res := a.RunLabTimeout([]string{"tun", act}, "", 180*time.Second) // WARP switches mode, and it waits until Tailscale is connected again
	a.Record(w, ss, a.ClientIP(r), "tun_"+act, "-", res)
}

// tunSilent mirrors STALE_S in tun.py: a service that has not reported for this long says nothing about where the traffic goes.
const tunSilent = 30 * time.Second

type tunReport struct {
	State string `json:"state"`
	Since int64  `json:"since"`
	Beat  int64  `json:"beat"`
	Kept  bool   `json:"kept"`
}

func readTun() (st tunReport, ok bool) {
	b, err := os.ReadFile(TunStatusFile)
	if err != nil || len(b) > 1<<14 {
		return st, false
	}
	ok = json.Unmarshal(b, &st) == nil
	return st, ok
}

// tunCovers: All apps coverage decides where every app goes. That includes holding the traffic and waiting for the connection, which have alerts of their own.
func tunCovers(now time.Time) bool {
	st, ok := readTun()
	if !ok || now.Sub(time.Unix(st.Beat, 0)).Abs() > tunSilent {
		return false
	}
	switch st.State {
	case "starting", "trial", "on", "held", "waiting":
		return true
	}
	return false
}

// TunFindings: the confirmed mode is holding all apps, is paused, or has failed. The file is small and owned by root.
func TunFindings(now time.Time) []Finding {
	st, ok := readTun()
	if !ok || st.Since <= 0 || st.Since > now.Unix()+60 {
		return nil
	}
	t := time.Unix(st.Since, 0).Format("2006-01-02 15:04")
	args := map[string]any{"time": t}
	switch st.State {
	case "held":
		return []Finding{{"tun-held", "warn", "Mode ketat menahan semua aplikasi", "sejak " + t + "; koneksi tidak menjawab, jadi aplikasi di Mac ini kehilangan internet", "tun.held", args}}
	case "waiting":
		return []Finding{{"tun-waiting", "warn", "Cakupan Semua aplikasi terjeda", "sejak " + t + "; koneksi tidak menjawab, jadi aplikasi keluar tanpa proxy", "tun.waiting", args}}
	case "failed":
		if !st.Kept { // a failed trial is already visible on the Proxy tab to whoever tried it
			return nil
		}
		return []Finding{{"tun-failed", "warn", "Cakupan Semua aplikasi berhenti", "sejak " + t + "; aplikasi keluar tanpa proxy", "tun.failed", args}}
	}
	return nil
}
