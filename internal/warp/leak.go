package warp

import (
	"net/http"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// SetStrict menyalakan/mematikan mode ketat: koneksi yang mati menahan lalu lintas yang tercakup, bukan membiarkannya keluar tanpa proxy.
func SetStrict(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	setOnOff(a, w, r, ss, "warp_strict", []string{"warp", "strict"}, nil)
}

// WebrtcStatus: browser terpasang dan apakah WebRTC-nya bisa diatur tanpa root.
func WebrtcStatus(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"webrtc", "status"}, 30*time.Second, "gagal membaca pengaturan browser")
}

// SetWebrtc mematikan WebRTC di Firefox atau mengembalikannya; browser lain tidak bisa diatur tanpa root (lihat cli/labcli/webrtc.py).
func SetWebrtc(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	setOnOff(a, w, r, ss, "webrtc_firefox", []string{"webrtc"}, []string{"firefox"})
}

// setOnOff menjalankan `lab <pre> on|off <post>` dari badan {"enabled": bool}, dengan step-up.
func setOnOff(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, audit string, pre, post []string) {
	var in struct {
		Enabled bool `json:"enabled"`
	}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	v, run := "off", turnOff
	if in.Enabled {
		v, run = "on", mutate
	}
	a.Record(w, ss, a.ClientIP(r), audit, v, run(a, append(append(pre, v), post...)))
}
