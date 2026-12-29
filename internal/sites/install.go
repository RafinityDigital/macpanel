package sites

import (
	"net/http"
	"regexp"
	"strconv"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

var newSiteRE = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]{0,28}[a-z0-9])?$`)

// ReservedNames: in addition to core.ProtectedSites. Same as RESERVED in cli/labcli/projects.py.
var ReservedNames = map[string]bool{"dev": true, "mysql": true, "mariadb": true, "postgres": true, "root": true}

// newNameOK: the name for a site that the installer or cloning will create. Names the panel protects are rejected: such a site could not be managed or removed.
func newNameOK(n string) bool {
	return newSiteRE.MatchString(n) && !ReservedNames[n] && !core.ProtectedSites[n]
}

var appNameRE = regexp.MustCompile(`^[a-z][a-z0-9-]*$`)

var runtimeRE = regexp.MustCompile(`^[0-9]{1,3}(\.[0-9]{1,3}){0,2}$`)

func Install(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Kind, Name, PHP, DB, Runtime string
		Port                         int
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	app := in.Kind == "go" || in.Kind == "python" || in.Kind == "nextjs"
	if in.Kind != "laravel" && in.Kind != "wordpress" && !app {
		core.WriteError(w, 400, "jenis: laravel, wordpress, go, python, atau nextjs")
		return
	}
	if !newNameOK(in.Name) {
		core.WriteError(w, 400, "nama: huruf kecil, angka, tanda hubung (maks 30), bukan nama sistem")
		return
	}
	if !a.NameFree(w, in.Name) {
		return
	}
	if app {
		if !appNameRE.MatchString(in.Name) {
			core.WriteError(w, 400, "nama proyek aplikasi diawali huruf")
			return
		}
		if in.Runtime != "" && !runtimeRE.MatchString(in.Runtime) {
			core.WriteError(w, 400, "versi runtime: mis. 24 atau 24.22.3")
			return
		}
		if in.Port != 0 && (in.Port < 1024 || in.Port > 65535 || core.BlockedPorts[in.Port] || in.Port == 9101) {
			core.WriteError(w, 400, "port 1024-65535, bukan port sistem")
			return
		}
		if !a.RequireStepUp(w, ss) {
			return
		}
		args := []string{"appinstall", in.Kind, in.Name}
		if in.Runtime != "" {
			args = append(args, "--runtime", in.Runtime)
		}
		if in.Port != 0 {
			args = append(args, "--port", strconv.Itoa(in.Port))
		}
		forget(a, in.Name)
		core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "install_"+in.Kind, in.Name, args, ""))
		return
	}
	// Empty PHP: lab picks the default PHP CLI (or the newest one installed); no default version is hardcoded here.
	if in.PHP != "" && !core.ValidPHP(in.PHP) {
		core.WriteError(w, 400, "versi PHP tidak valid (8.2 atau lebih baru)")
		return
	}
	if in.DB == "" {
		in.DB = "mariadb"
	}
	if in.DB != "mariadb" && in.DB != "mysql" {
		core.WriteError(w, 400, "database: mariadb atau mysql")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"appinstall", in.Kind, in.Name}
	if in.PHP != "" {
		args = append(args, "--php", in.PHP)
	}
	args = append(args, "--db", in.DB)
	forget(a, in.Name)
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "install_"+in.Kind, in.Name, args, ""))
}

func Clone(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	src, ok := a.SiteParam(w, r, true)
	if !ok || !a.NotForCopy(w, src) {
		return
	}
	var in struct {
		Dst    string
		WithDB bool `json:"with_db"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !newNameOK(in.Dst) || in.Dst == src {
		core.WriteError(w, 400, "nama tujuan: huruf kecil, angka, tanda hubung (maks 30), bukan nama sistem atau sama dengan sumber")
		return
	}
	if !a.NameFree(w, in.Dst) || !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"siteclone", src, in.Dst}
	if in.WithDB {
		args = append(args, "--with-db")
	}
	forget(a, in.Dst)
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "site_clone", src+" -> "+in.Dst, args, ""))
}
