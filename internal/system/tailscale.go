package system

import (
	"encoding/json"
	"net/http"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Tailnet: summary of `macpanel tailscale status`. Read-only; changes (start/stop/uninstall) need sudo and are made by the owner in the terminal, so there is no
// write endpoint (the panel does not hold root).
type Tailnet struct {
	State       string   `json:"state"`
	SelfOnline  bool     `json:"self_online"`
	Peers       int      `json:"peers"`
	PeersOnline int      `json:"peers_online"`
	Health      []string `json:"health"`
	IP          *string  `json:"ip"`
	Name        *string  `json:"name"`
	Version     *string  `json:"version"`
}

type TailscaleInfo struct {
	Formula bool `json:"formula"`
	// Tailscale.app is installed (not the Homebrew package), also while it is closed.
	App         bool     `json:"app"`
	DaemonPlist bool     `json:"daemon_plist"`
	Tailnet     *Tailnet `json:"tailnet"`
	Error       *string  `json:"error"`
	// From `macpanel tailscale devices` (cached for a short time); DevicesFailed tells "could not be read" apart from "none".
	Devices       []core.TailDevice `json:"devices"`
	DevicesFailed bool              `json:"devices_failed"`
}

var tailStates = map[string]bool{"Running": true, "Stopped": true, "NeedsLogin": true, "NeedsMachineAuth": true, "Starting": true, "NoState": true}

// TailscaleStatus parses the output of lab again and limits its values before they reach the browser.
func TailscaleStatus(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	res := a.RunLabTimeout([]string{"tailscale", "status"}, "", 20*time.Second)
	if res.Code != 0 {
		core.WriteError(w, 502, "gagal membaca status Tailscale")
		return
	}
	var in TailscaleInfo
	if err := json.Unmarshal([]byte(res.Out), &in); err != nil {
		core.WriteError(w, 502, "keluaran Tailscale tidak terbaca")
		return
	}
	if t := in.Tailnet; t != nil {
		if !tailStates[t.State] {
			t.State = "NoState"
		}
		if len(t.Health) > 3 {
			t.Health = t.Health[:3]
		}
	}
	in.Devices, in.DevicesFailed = []core.TailDevice{}, false
	if t := in.Tailnet; t != nil && t.State == "Running" {
		snap := core.Tailnet(a)
		in.DevicesFailed = snap.Err != ""
		if snap.Devices != nil {
			in.Devices = snap.Devices
		}
	}
	core.WriteJSON(w, 200, in)
}
