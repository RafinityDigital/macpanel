package sites

import (
	"net/http"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Site sources other than a typed path: a new folder, wwwroot folders that are not a site yet, a git repository, and site folders deleted earlier.

// gitHost, gitHTTPS, gitSSH, gitBranch: same as HOST, HTTPS_RE, SSH_RE and BRANCH_RE in cli/labcli/gitrepo.py (checked by cli/tests/test_go_contract.py).
const gitHost = `[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?`

var gitHTTPS = regexp.MustCompile(`^https://(` + gitHost + `)(?::[0-9]{1,5})?/[A-Za-z0-9._~][A-Za-z0-9._~/-]{0,250}$`)

var gitSSH = regexp.MustCompile(`^git@(` + gitHost + `):[A-Za-z0-9._~/][A-Za-z0-9._~/-]{0,250}$`)

var gitBranch = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$`)

// gitSecret matches an address that carries a user name, password or token. It is refused before anything is recorded, and never repeated in the response.
var gitSecret = regexp.MustCompile(`(?i)^[a-z+]+://[^/]*@|[?&#]`)

var replacedRE = regexp.MustCompile(`^([a-z0-9][a-z0-9-]{0,39})-\d{8}-\d{6}$`)

// SiteNew makes a new folder with a sample page, then its site.
func SiteNew(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Name, PHP string
		Apache    bool
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !newNameOK(in.Name) {
		core.WriteError(w, 400, "nama: huruf kecil, angka, tanda hubung (maks 30), bukan nama sistem")
		return
	}
	if !a.NameFree(w, in.Name) {
		return
	}
	args := []string{"site", "new", in.Name}
	if in.PHP != "" {
		if !core.ValidPHP(in.PHP) {
			core.WriteError(w, 400, "versi PHP tidak valid (8.2 atau lebih baru)")
			return
		}
		args = append(args, "--php", in.PHP)
	}
	if in.Apache {
		args = append(args, "--apache")
	}
	forget(a, in.Name)
	a.Record(w, ss, a.ClientIP(r), "site_new", in.Name, a.Mutate(args, ""))
}

// SiteGit clones a repository into a new site. PHP-FPM runs the fetched code right away, so it asks for the password again.
func SiteGit(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Name, URL, Branch, PHP string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !newNameOK(in.Name) {
		core.WriteError(w, 400, "nama: huruf kecil, angka, tanda hubung (maks 30), bukan nama sistem")
		return
	}
	if gitSecret.MatchString(in.URL) {
		core.WriteError(w, 400, "alamat repositori memuat nama pengguna, kata sandi, atau token. Hapus bagian itu; untuk repositori privat pakai alamat git@host:path dan kunci deploy")
		return
	}
	if !gitHTTPS.MatchString(in.URL) && !gitSSH.MatchString(in.URL) || strings.Contains(in.URL, "..") {
		core.WriteError(w, 400, "alamat repositori harus https://host/path atau git@host:path")
		return
	}
	if !a.NameFree(w, in.Name) {
		return
	}
	args := []string{"site", "clone", in.Name, in.URL}
	if in.Branch != "" {
		if !gitBranch.MatchString(in.Branch) || strings.Contains(in.Branch, "..") {
			core.WriteError(w, 400, "nama branch tidak valid")
			return
		}
		args = append(args, "--branch", in.Branch)
	}
	if in.PHP != "" {
		if in.PHP != "none" && !core.ValidPHP(in.PHP) {
			core.WriteError(w, 400, "versi PHP tidak valid (8.2 atau lebih baru)")
			return
		}
		args = append(args, "--php", in.PHP)
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	forget(a, in.Name)
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "site_git", in.Name+" <- "+in.URL, args, ""))
}

func Folders(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"site", "folders"}, 60*time.Second, "gagal membaca daftar folder")
}

// Folder answers the Delete dialog: the site's project folder, its size, and whether it may go too. Works for paused sites as well.
func Folder(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name := r.PathValue("name")
	if !core.SiteRE.MatchString(name) || core.ProtectedSites[name] {
		core.WriteError(w, 400, "situs ini dilindungi atau namanya tidak valid")
		return
	}
	out, ok := core.LabMap(a, []string{"site", "folder", name}, 60*time.Second)
	if !ok {
		core.WriteError(w, 502, "gagal membaca folder situs ini")
		return
	}
	all, _ := a.Copies()
	out["copies"] = all.Of(name) // these go together with the site (Remove)
	core.WriteJSON(w, 200, out)
}

// Replaced restores or discards a site folder kept in backup/replaced.
func Replaced(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ ID, Action, Confirm string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	m := replacedRE.FindStringSubmatch(in.ID)
	if m == nil || in.Action != "restore" && in.Action != "purge" {
		core.WriteError(w, 400, "folder atau aksinya tidak valid")
		return
	}
	if in.Action == "purge" && in.Confirm != m[1] {
		core.WriteError(w, 400, "ketik ulang nama situs untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	// A large folder may be on another disk, so moving or deleting it can take longer than the limit for quick actions.
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "folder_"+in.Action, in.ID, []string{"site", "replaced", in.Action, in.ID}, ""))
}

// buildTarget is a build folder that does not exist yet (dist/ is usually not in git). Known names only, inside a folder that does exist.
func buildTarget(a *core.App, target string) (string, bool) {
	up, err := a.UnderDev(filepath.Dir(target))
	base := filepath.Base(target)
	if err != nil || !slices.Contains(webDirs, base) {
		return "", false
	}
	return filepath.Join(up, base), true
}
