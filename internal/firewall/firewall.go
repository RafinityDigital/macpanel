// Package firewall: rules to block/allow ports (pf) from the panel. The panel has NO root rights and does not run sudo: all changes go through `macpanel firewall`,
// which talks to a small root helper (cmd/fwhelper) over a Unix socket.
package firewall

import (
	"fmt"
	"net/http"
	"strconv"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// The list of protected ports for the UI to show (the helper still has the final say). A test keeps it equal to internal/fwhelper.
var (
	ProtectedAny  = []int{22}
	ProtectedNone = []int{53, 80, 443, 9100, 9101, 41641}
)

const InstallCmd = "macpanel firewall install"

type pending struct {
	Until int64 `json:"until"`
}

type helper struct {
	Installed bool     `json:"installed"`
	Reachable bool     `json:"reachable"`
	Version   *int     `json:"version"`
	Outdated  bool     `json:"outdated"`
	PFEnabled *bool    `json:"pf_enabled"`
	Active    []int    `json:"active"`
	Pending   *pending `json:"pending"`
	Error     string   `json:"error"`
}

type rule struct {
	Port int    `json:"port"`
	Mode string `json:"mode"`
}

type status struct {
	Helper         helper `json:"helper"`
	RustdeskLegacy bool   `json:"rustdesk_legacy"`
	Ports          []rule `json:"ports"`
	Written        []int  `json:"port_tertulis_diblokir"`
}

type statusOut struct {
	status
	InstallCmd    string `json:"install_cmd"`
	ProtectedAny  []int  `json:"protected_any"`
	ProtectedNone []int  `json:"protected_none"`
	MaxRevert     int    `json:"max_revert"`
}

// MaxRevert: the limit of the automatic rollback (seconds), the same as in the helper.
const MaxRevert = 600

func Status(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	res := a.RunLabTimeout([]string{"firewall", "status"}, "", 25*time.Second)
	var st status
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &st) {
		core.WriteError(w, 502, "gagal membaca status firewall")
		return
	}
	if st.Ports == nil {
		st.Ports = []rule{}
	}
	if st.Helper.Active == nil {
		st.Helper.Active = []int{}
	}
	if st.Written == nil {
		st.Written = []int{}
	}
	core.WriteJSON(w, 200, statusOut{status: st, InstallCmd: InstallCmd, ProtectedAny: ProtectedAny, ProtectedNone: ProtectedNone, MaxRevert: MaxRevert})
}

// SetRule: adds/changes/removes one rule. mode: tailnet (block from the LAN, allow the tailnet), none (block completely), remove (remove the rule).
func SetRule(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Port        int    `json:"port"`
		Mode        string `json:"mode"`
		RevertAfter int    `json:"revert_after"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Port < 1 || in.Port > 65535 {
		core.WriteError(w, 400, "port harus 1-65535")
		return
	}
	if in.Mode != "tailnet" && in.Mode != "none" && in.Mode != "remove" {
		core.WriteError(w, 400, "mode: tailnet, none, atau remove")
		return
	}
	if in.RevertAfter < 0 || in.RevertAfter > MaxRevert {
		core.WriteError(w, 400, fmt.Sprintf("revert_after 0-%d detik", MaxRevert))
		return
	}
	if !a.RequireStepUp(w, ss) { // changes the firewall
		return
	}
	port := strconv.Itoa(in.Port)
	rev := strconv.Itoa(in.RevertAfter)
	args := []string{"firewall", "unblock", port, "--revert-after", rev}
	action := "firewall_unblock"
	if in.Mode != "remove" {
		args = []string{"firewall", "block", port, "--allow", in.Mode, "--revert-after", rev}
		action = "firewall_block"
	}
	a.Record(w, ss, a.ClientIP(r), action, port+" "+in.Mode, a.Mutate(args, ""))
}

// Confirm keeps a change that is waiting for its automatic rollback. Deliberately without step-up: this is a protective step that must always be within reach,
// and the original change already passed step-up. It does not queue on a.Mu: its time limit keeps running during an update or a restore. The helper itself
// refuses a request that arrives while it is working on another one.
func Confirm(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	defer a.MutGen.Add(1)
	a.Record(w, ss, a.ClientIP(r), "firewall_confirm", "-", a.RunLab([]string{"firewall", "confirm"}, ""))
}

// ResetLimiter clears the count of wrong passwords (used by tests).
func ResetLimiter() { core.SudoPass.ResetAll() }

// Install installs the root helper. The sudo password is sent over stdin to `macpanel firewall install --password-stdin`, never through arguments/env, is not
// stored, and is removed from the output before it is recorded. Only one fixed command; no free execution.
func Install(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Password string `json:"password"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	a.RunSudo(w, r, ss, "firewall_install", []string{"firewall", "install", "--password-stdin"}, in.Password, 90*time.Second)
}

// Uninstall removes the helper and all rules through the helper itself (without a password).
func Uninstall(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "firewall_uninstall", "-", a.Mutate([]string{"firewall", "uninstall"}, ""))
}
