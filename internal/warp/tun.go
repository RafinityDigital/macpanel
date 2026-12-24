package warp

import (
	"encoding/json"
	"net/http"
	"os"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Cakupan "Semua aplikasi" (TUN). Panel tetap tanpa root: tindakannya hanya permintaan lewat `lab tun` ke layanan root yang dipasang pemilik sendiri.
// Batas waktu percobaan dan pengembalian jaringan ditegakkan layanan itu, jadi tetap jalan walau panel ini mati.

// TunStatusFile ditulis layanan root dan hanya dibaca di sini. Variabel supaya tes tidak membaca berkas mesin ini.
var TunStatusFile = "/Library/MacPanelTun/box/status.json"

func TunStatus(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"tun", "status"}, 30*time.Second, "gagal membaca keadaan cakupan Semua aplikasi")
}

// TunSetup dan TunRemove memasang atau menghapus layanan root-nya. Password lewat stdin `lab`, dengan pembatas percobaan yang sama dengan firewall.
func TunSetup(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	tunSudo(a, w, r, ss, "setup", 720*time.Second) // bisa mengunduh paket resmi mihomo, lalu menyalakan lagi yang tadinya menyala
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

// TunAction: trial dan keep butuh step-up. off tidak: mengembalikan jaringan tidak boleh tertahan oleh kolom password.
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
	if act != "off" { // off tidak antre: pemulihan atau pembaruan yang berjalan berjam-jam tidak boleh menahan pengembalian jaringan
		a.Mu.Lock()
		defer a.Mu.Unlock()
	}
	res := a.RunLabTimeout([]string{"tun", act}, "", 180*time.Second) // WARP berpindah mode dan Tailscale ditunggu tersambung lagi
	a.Record(w, ss, a.ClientIP(r), "tun_"+act, "-", res)
}

// TunFindings: mode yang sudah dikonfirmasi sedang menahan semua aplikasi, terjeda, atau gagal. Berkasnya kecil dan milik root.
func TunFindings(now time.Time) []Finding {
	b, err := os.ReadFile(TunStatusFile)
	if err != nil || len(b) > 1<<14 {
		return nil
	}
	var st struct {
		State string `json:"state"`
		Since int64  `json:"since"`
		Kept  bool   `json:"kept"`
	}
	if json.Unmarshal(b, &st) != nil || st.Since <= 0 || st.Since > now.Unix()+60 {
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
		if !st.Kept { // percobaan yang gagal sudah terlihat di tab Proxy oleh yang mencobanya
			return nil
		}
		return []Finding{{"tun-failed", "warn", "Cakupan Semua aplikasi berhenti", "sejak " + t + "; aplikasi keluar tanpa proxy", "tun.failed", args}}
	}
	return nil
}
