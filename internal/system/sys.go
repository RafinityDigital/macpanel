package system

import (
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/roqianjas/macpanel/internal/core"
	"github.com/roqianjas/macpanel/internal/store"
)

func SysProcs(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "procs"}, 20e9, "gagal membaca proses")
}

func SysDisk(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "disk"}, 120e9, "gagal menghitung pemakaian disk")
}

// SysVolumes: semua disk/volume yang terpasang (internal, eksternal, jaringan).
func SysVolumes(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "volumes"}, 30e9, "gagal membaca daftar disk")
}

// SysVol: GET /api/sys/vol. Hasil telusur disk eksternal yang tersimpan (pemakaian per folder + file besar). Hanya membaca.
func SysVol(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "vol", "last"}, 30e9, "gagal membaca hasil telusur disk")
}

// SysVolScan: POST /api/sys/vol/scan {mount}. Menelusuri satu disk eksternal (maks 180 detik) sebagai job.
// Jalur hanya disaring bentuknya di sini; CLI mencocokkannya ke daftar disk eksternal yang benar-benar terpasang.
func SysVolScan(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Mount string }
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if !ValidMount(in.Mount) {
		core.WriteError(w, 400, "titik pasang disk tidak valid")
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "vol_scan", in.Mount, []string{"sys", "vol", "scan", in.Mount}, ""))
}

// ValidMount: /Volumes/<satu nama>, tanpa pemisah lain, "..", karakter kendali, atau awalan "-" (bukan opsi CLI).
func ValidMount(m string) bool {
	name, ok := strings.CutPrefix(m, "/Volumes/")
	if !ok || name == "" || len(m) > 255 || strings.Contains(name, "/") || name == "." || name == ".." || strings.HasPrefix(name, "-") {
		return false
	}
	for _, c := range name {
		if c < 0x20 || c == 0x7f {
			return false
		}
	}
	return true
}

func SysSecurity(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "security"}, 30e9, "gagal membaca status keamanan")
}

func SysKill(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ PID int }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.PID < 2 || in.PID > 4194304 {
		core.WriteError(w, 400, "pid tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	pid := strconv.Itoa(in.PID)
	a.Record(w, ss, a.ClientIP(r), "proc_kill", pid, a.Mutate([]string{"sys", "kill", pid}, ""))
}

func SysDNS(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "dns"}, 60*time.Second, "gagal membaca DNS")
}

func Health(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.WriteJSON(w, 200, map[string]string{"status": "ok"})
}
