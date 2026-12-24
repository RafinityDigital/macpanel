// Package firewall: aturan blokir/izinkan port (pf) dari panel. Panel TIDAK memegang hak root dan tidak menjalankan sudo:
// semua perubahan lewat `lab firewall`, yang berbicara dengan helper root kecil (cmd/fwhelper) lewat socket Unix.
package firewall

import (
	"fmt"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/roqianjas/macpanel/internal/core"
	"github.com/roqianjas/macpanel/internal/store"
)

// Daftar port terlindungi untuk ditampilkan UI (helper tetap penentu akhir). Dijaga tes agar sama dengan internal/fwhelper.
var (
	ProtectedAny  = []int{22}
	ProtectedNone = []int{53, 80, 443, 9100, 9101, 41641}
)

const InstallCmd = "lab firewall install"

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

// MaxRevert: batas pengembalian otomatis (detik), sama dengan helper.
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

// SetRule: tambah/ubah/hapus satu aturan. mode: tailnet (blokir dari LAN, tailnet boleh), none (blokir total), remove (hapus).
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
	if !a.RequireStepUp(w, ss) { // mengubah firewall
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

// Confirm menahan perubahan yang sedang menunggu pengembalian otomatis. Sengaja tanpa step-up: ini langkah pelindung
// yang harus selalu terjangkau, sedangkan perubahan awalnya sudah melewati step-up. Tidak antre di a.Mu: batas waktunya terus berjalan
// selama pembaruan atau pemulihan. Helper sendiri menolak permintaan yang datang selagi mengerjakan yang lain.
func Confirm(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	defer a.MutGen.Add(1)
	a.Record(w, ss, a.ClientIP(r), "firewall_confirm", "-", a.RunLab([]string{"firewall", "confirm"}, ""))
}

// ResetLimiter mengosongkan hitungan password salah (dipakai tes).
func ResetLimiter() { core.SudoPass.ResetAll() }

// Install memasang helper root. Password sudo dikirim lewat stdin ke `lab firewall install --password-stdin`, tidak pernah lewat
// argumen/env, tidak disimpan, dan dibuang dari keluaran sebelum dicatat. Satu perintah tetap saja; bukan eksekusi bebas.
func Install(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Password string `json:"password"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !core.ValidPassword(in.Password) {
		core.WriteError(w, 400, "password tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	now := a.Now()
	if core.SudoPass.Locked(ss.User, now) {
		a.Store.Audit(ss.User, "firewall_install", "diblokir sementara: terlalu banyak password salah", a.ClientIP(r), now)
		core.WriteError(w, 429, "terlalu banyak password salah; coba lagi dalam 10 menit")
		return
	}
	res := a.RunLabTimeout([]string{"firewall", "install", "--password-stdin"}, in.Password+"\n", 90*time.Second)
	res.Out = strings.ReplaceAll(res.Out, in.Password, "[disembunyikan]")
	in.Password = ""
	if res.Code == core.ExitBadPassword {
		core.SudoPass.Fail(ss.User, now)
		a.Store.Audit(ss.User, "firewall_install", "password salah", a.ClientIP(r), now)
		core.WriteError(w, 403, "password salah")
		return
	}
	core.SudoPass.Reset(ss.User)
	a.Record(w, ss, a.ClientIP(r), "firewall_install", "-", res)
}

// Uninstall menghapus helper dan semua aturan lewat helper itu sendiri (tanpa password).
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
