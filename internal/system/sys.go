package system

import (
	"net/http"
	"strconv"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

func SysProcs(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "procs", "--all"}, 20e9, "gagal membaca proses")
}

func SysDisk(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "disk", "--cached"}, 120e9, "gagal menghitung pemakaian disk")
}

// SysDiskRecount: POST /api/sys/disk/recount. Menghitung ulang pemakaian per folder (du, belasan detik) sebagai job;
// GET /api/sys/disk menampilkan hasil tersimpan seketika supaya tab Ruang disk tidak menunggu du.
func SysDiskRecount(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "disk_recount", "", []string{"sys", "disk"}, ""))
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
	if !core.ValidMount(in.Mount) {
		core.WriteError(w, 400, "titik pasang disk tidak valid")
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "vol_scan", in.Mount, []string{"sys", "vol", "scan", in.Mount}, ""))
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

// SysDNS: GET /api/sys/dns. Tiap pemeriksaan di `lab sys dns` dibatasi 1 sampai 2 detik, jadi batas di sini hanya jaring pengaman.
func SysDNS(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "dns"}, 15*time.Second, "gagal membaca DNS")
}

func Health(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.WriteJSON(w, 200, map[string]string{"status": "ok"})
}
