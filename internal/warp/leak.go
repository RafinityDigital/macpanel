package warp

import (
	"net/http"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// SetStrict turns strict mode on/off: a dead connection holds the traffic it covers instead of letting it out without a proxy.
func SetStrict(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	setOnOff(a, w, r, ss, "warp_strict", []string{"warp", "strict"}, nil)
}

// WebrtcStatus: the installed browsers and whether their WebRTC can be set without root.
func WebrtcStatus(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"webrtc", "status"}, 30*time.Second, "gagal membaca pengaturan browser")
}

// SetWebrtc turns WebRTC off in Firefox or puts it back; other browsers cannot be set without root (see cli/labcli/webrtc.py).
func SetWebrtc(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	setOnOff(a, w, r, ss, "webrtc_firefox", []string{"webrtc"}, []string{"firefox"})
}

// setOnOff runs `macpanel <pre> on|off <post>` from the body {"enabled": bool}, with step-up.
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
