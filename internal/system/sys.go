package system

import (
	"net"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/version"
)

func SysProcs(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "procs", "--all"}, 20e9, "gagal membaca proses")
}

func SysDisk(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "disk", "--cached"}, 120e9, "gagal menghitung pemakaian disk")
}

// SysDiskRecount: POST /api/sys/disk/recount. Counts the usage per folder again (du, more than ten seconds) as a job; GET /api/sys/disk shows the stored result
// at once so that the Disk space tab does not wait for du.
func SysDiskRecount(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "disk_recount", "", []string{"sys", "disk"}, ""))
}

// SysFolder: GET /api/sys/folder?path=. What takes up the space inside one folder, one level at a time. Admins only: it shows names from the home folder. lab
// decides which folders may be seen.
func SysFolder(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	path := r.URL.Query().Get("path")
	if !folderRE.MatchString(path) {
		core.WriteError(w, 400, "nama folder tidak valid")
		return
	}
	var out map[string]any
	if why, ok := a.LabData([]string{"sys", "folder", path}, 100*time.Second, &out); !ok { // names are shown as they are: the next request needs the exact path
		msg := strings.TrimSpace(strings.TrimPrefix(why, "lab:"))
		if msg == "" || len(msg) > 300 {
			msg = "gagal menghitung isi folder"
		}
		core.WriteError(w, 502, msg)
		return
	}
	core.WriteJSON(w, 200, out)
}

var folderRE = regexp.MustCompile(`^(~|~?/[^\x00-\x1f\x7f]{1,900})$`)

// SysVolumes: all mounted disks/volumes (internal, external, network).
func SysVolumes(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "volumes"}, 30e9, "gagal membaca daftar disk")
}

// SysVol: GET /api/sys/vol. The stored scan result of an external disk (usage per folder + large files). Read-only.
func SysVol(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "vol", "last"}, 30e9, "gagal membaca hasil telusur disk")
}

// SysVolScan: POST /api/sys/vol/scan {mount}. Scans one external disk (at most 180 seconds) as a job. Only the format of the path is checked here; the CLI
// matches it against the list of external disks that are really mounted.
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

// SysDNS: GET /api/sys/dns. Every check in `lab sys dns` is limited to 1 to 2 seconds, so the limit here is only a safety net.
func SysDNS(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "dns"}, 15*time.Second, "gagal membaca DNS")
}

// Health says that the panel is up. Only a request made directly on this Mac gets the version (`lab update check` compares it with the latest release);
// a visitor who comes through nginx may not be signed in.
func Health(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	m := map[string]string{"status": "ok"}
	if fromThisMac(r) {
		m["version"] = version.Version
	}
	core.WriteJSON(w, 200, m)
}

// fromThisMac is true when nothing sits in between. The sender address alone is not enough, because nginx also reaches the panel from loopback.
func fromThisMac(r *http.Request) bool {
	if r.Header.Get("X-Forwarded-For") != "" || r.Header.Get("X-Real-IP") != "" || r.Header.Get("Forwarded") != "" {
		return false
	}
	for _, addr := range []string{r.RemoteAddr, r.Host} {
		host, _, _ := net.SplitHostPort(addr)
		if ip := net.ParseIP(host); ip == nil || !ip.IsLoopback() {
			return false
		}
	}
	return true
}
