// Package warp: the Proxy tab of the panel (system proxy, connections, Cloudflare WARP, encrypted DNS). Every action goes through `lab` (no sudo, no shell from
// a string).
//
// Rule enforced here AND in lab (two layers): only the modes `proxy`, `doh`, `dot`. The full tunnel modes (`warp`, `warp+doh`, `warp+dot`, `tunnel_only`) cut
// off Tailscale on a Mac mini (confirmed), so they are rejected before they reach lab.
package warp

import (
	"net/http"
	"regexp"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// SafeModes is kept the same as cli/labcli/warp.py SAFE_MODES by a test.
var SafeModes = []string{"proxy", "doh", "dot"}

func safeMode(m string) bool {
	for _, s := range SafeModes {
		if m == s {
			return true
		}
	}
	return false
}

func Status(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"warp", "status"}, 30*time.Second, "gagal membaca status WARP")
}

func Connect(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "warp_connect", "-", mutate(a, []string{"warp", "connect"}))
}

func Disconnect(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "warp_disconnect", "-", turnOff(a, []string{"warp", "disconnect"}))
}

func SetMode(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Mode string `json:"mode"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !safeMode(in.Mode) {
		core.WriteError(w, 400, "mode ditolak: hanya proxy, doh, atau dot. Mode terowongan penuh memutus Tailscale (akses jarak jauh) di mesin ini")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "warp_mode", in.Mode, mutate(a, []string{"warp", "mode", in.Mode}))
}

// SetSysProxy turns the macOS system proxy on/off (it applies to Chrome, Safari and apps that follow the system settings).
func SetSysProxy(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	setOnOff(a, w, r, ss, "warp_sysproxy", []string{"warp", "sysproxy"}, nil)
}

// IPCheck compares the IP that the outside world sees: direct vs through the active connection. The addresses come back already masked by lab.
func IPCheck(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	core.LabJSON(a, w, []string{"warp", "ip"}, 45*time.Second, "gagal memeriksa IP keluar")
}

// sudoAction runs `macpanel warp <act> --password-stdin`. The sudo password is sent through stdin, never through arguments or env, is not stored, and is masked in
// the output before it is recorded. Wrong attempts are limited (a limiter shared with the firewall helper).
func sudoAction(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, act string, timeout time.Duration) {
	var in struct {
		Password string `json:"password"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	runSudo(a, w, r, ss, "warp_"+act, []string{"warp", act, "--password-stdin"}, in.Password, timeout)
	in.Password = "" // not kept in the request struct after use
}

// runSudo: the shared part of every action that needs the sudo password; the logic is in core.App.RunSudo.
func runSudo(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, audit string, args []string, password string, timeout time.Duration) {
	a.RunSudo(w, r, ss, audit, args, password, timeout)
}

// Install installs WARP (official download, installer, registration, proxy mode). It does not connect.
func Install(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	sudoAction(a, w, r, ss, "install", 1500*time.Second)
}

// Uninstall removes WARP through Cloudflare's official uninstaller. Lab refuses this while the system proxy is on through WARP.
func Uninstall(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	sudoAction(a, w, r, ss, "uninstall", 180*time.Second)
}

// ProjectRE mirrors a valid Compose project name (lowercase letters, digits, - and _), same as PROJ_RE in the CLI.
var ProjectRE = regexp.MustCompile(`^[a-z0-9][a-z0-9_-]{0,60}$`)

// Apps: the detected Docker apps (installed from the catalog + running Compose projects) with the proxy status of every app, plus `docker` (running or not).
// `?probe=0` skips the reachability test (which runs a temporary container): enough to know which apps still use the proxy.
func Apps(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	args := []string{"warp", "app", "status"}
	if r.URL.Query().Get("probe") == "0" {
		args = append(args, "--no-probe")
	}
	core.LabJSON(a, w, args, 90*time.Second, "gagal membaca status proxy aplikasi")
}

// SetApp turns the panel's proxy on/off for one app (writes its proxy setting and then restarts the app container).
func SetApp(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		ID      string `json:"id"`
		Enabled bool   `json:"enabled"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !ProjectRE.MatchString(in.ID) {
		core.WriteError(w, 400, "id aplikasi tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	v := "off"
	if in.Enabled {
		v = "on"
	}
	a.Mu.Lock() // one mutating action at a time
	res := a.RunLabTimeout([]string{"warp", "app", v, in.ID}, "", 150*time.Second)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "warp_app", in.ID+" "+v, res)
}
