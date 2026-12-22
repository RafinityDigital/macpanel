// Package warp: tab Proxy di panel (proxy sistem, koneksi, Cloudflare WARP, DNS terenkripsi). Semua tindakan lewat `lab` (tanpa sudo, tanpa shell dari string).
//
// Aturan yang ditegakkan di sini DAN di lab (dua lapis): hanya mode `proxy`, `doh`, `dot`. Mode terowongan penuh (`warp`, `warp+doh`,
// `warp+dot`, `tunnel_only`) memutus Tailscale di Mac mini ini (terbukti), jadi ditolak sebelum sampai ke lab.
package warp

import (
	"net/http"
	"regexp"
	"time"

	"github.com/roqianjas/macpanel/internal/core"
	"github.com/roqianjas/macpanel/internal/store"
)

// SafeModes dijaga tes agar sama dengan cli/labcli/warp.py SAFE_MODES.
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
	a.Record(w, ss, a.ClientIP(r), "warp_connect", "-", a.Mutate([]string{"warp", "connect"}, ""))
}

func Disconnect(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "warp_disconnect", "-", a.Mutate([]string{"warp", "disconnect"}, ""))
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
	a.Record(w, ss, a.ClientIP(r), "warp_mode", in.Mode, a.Mutate([]string{"warp", "mode", in.Mode}, ""))
}

// SetSysProxy menyalakan/mematikan proxy sistem macOS (berlaku untuk Chrome, Safari, dan aplikasi yang mengikuti pengaturan sistem).
func SetSysProxy(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Enabled bool `json:"enabled"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	v := "off"
	if in.Enabled {
		v = "on"
	}
	a.Record(w, ss, a.ClientIP(r), "warp_sysproxy", v, a.Mutate([]string{"warp", "sysproxy", v}, ""))
}

// IPCheck membandingkan IP yang terlihat dunia luar: langsung vs lewat koneksi aktif. Alamat dikembalikan sudah disamarkan oleh lab.
func IPCheck(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	core.LabJSON(a, w, []string{"warp", "ip"}, 45*time.Second, "gagal memeriksa IP keluar")
}

// sudoAction menjalankan `lab warp <act> --password-stdin`. Password sudo dikirim lewat stdin, tidak pernah lewat argumen atau env,
// tidak disimpan, dan disamarkan dari keluaran sebelum dicatat. Percobaan salah dibatasi (pembatas bersama dengan helper firewall).
func sudoAction(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, act string, timeout time.Duration) {
	var in struct {
		Password string `json:"password"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	runSudo(a, w, r, ss, "warp_"+act, []string{"warp", act, "--password-stdin"}, in.Password, timeout)
	in.Password = "" // tidak disimpan di struct permintaan setelah dipakai
}

// runSudo: bagian bersama semua aksi yang butuh password sudo; logikanya ada di core.App.RunSudo.
func runSudo(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, audit string, args []string, password string, timeout time.Duration) {
	a.RunSudo(w, r, ss, audit, args, password, timeout)
}

// Install memasang WARP (unduh resmi, installer, daftar, mode proxy). Tidak menyambung.
func Install(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	sudoAction(a, w, r, ss, "install", 900*time.Second)
}

// Uninstall menghapus WARP lewat penghapus resmi Cloudflare. Lab menolaknya selama proxy sistem menyala lewat WARP.
func Uninstall(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	sudoAction(a, w, r, ss, "uninstall", 180*time.Second)
}

// ProjectRE mencerminkan nama proyek Compose yang sah (huruf kecil, angka, - dan _), sama dengan PROJ_RE di CLI.
var ProjectRE = regexp.MustCompile(`^[a-z0-9][a-z0-9_-]{0,60}$`)

// Apps: aplikasi Docker yang terdeteksi (katalog terpasang + proyek Compose berjalan) dengan status proxy per aplikasi, plus `docker` (jalan atau tidak).
// `?probe=0` melewati uji jangkauan (yang menjalankan container sementara): cukup untuk mengetahui aplikasi mana yang masih memakai proxy.
func Apps(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	args := []string{"warp", "app", "status"}
	if r.URL.Query().Get("probe") == "0" {
		args = append(args, "--no-probe")
	}
	core.LabJSON(a, w, args, 90*time.Second, "gagal membaca status proxy aplikasi")
}

// SetApp menyalakan/mematikan proxy dari panel untuk satu aplikasi (menulis setting proxy-nya lalu merestart container aplikasi).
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
	a.Mu.Lock() // satu aksi mutasi pada satu waktu
	res := a.RunLabTimeout([]string{"warp", "app", v, in.ID}, "", 150*time.Second)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "warp_app", in.ID+" "+v, res)
}
