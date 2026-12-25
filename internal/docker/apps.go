package docker

import (
	"net/http"
	"regexp"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// The catalog of Docker apps (manifests on the lab side). All values from lab are validated again here.

var (
	appIDRE   = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{0,29}$`)
	appRefRE  = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._/-]{0,60}$`)
	appSiteRE = regexp.MustCompile(`^([a-z0-9][a-z0-9.-]{0,60})?$`)
	appStates = map[string]bool{"not_installed": true, "stopped": true, "running": true, "removed": true}
	appKinds  = map[string]bool{"git": true, "image": true}
	appCats   = map[string]bool{"monitoring": true, "database": true, "developer": true, "productivity": true, "network": true, "storage": true, "media": true, "other": true}
	appPathRE = regexp.MustCompile(`^(/[A-Za-z0-9._~/-]{0,100})?$`)
	srcIDRE   = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{0,19}$`)
	srcURLRE  = regexp.MustCompile(`^https://[A-Za-z0-9][A-Za-z0-9.-]{0,100}\.[a-z]{2,}(:[0-9]{1,5})?/[A-Za-z0-9._~/-]{1,200}$`)
)

type AppInfo struct {
	ID         string `json:"id"`
	Name       string `json:"name"`
	Desc       string `json:"desc"`
	State      string `json:"state"`
	Ref        string `json:"ref"`
	Site       string `json:"site"`
	Containers int    `json:"containers"`
	Running    int    `json:"running"`
	DataKept   bool   `json:"data_kept"`
	Kind       string `json:"kind"`
	Category   string `json:"category"`
	RAMMB      int    `json:"ram_mb"`
	Verified   bool   `json:"verified"`
	Source     string `json:"source"`
	Notes      string `json:"notes"`
	OpenPath   string `json:"open_path"`
}

type AppRef struct {
	Ref  string `json:"ref"`
	Kind string `json:"kind"`
}

func appID(w http.ResponseWriter, r *http.Request) (string, bool) {
	id := r.PathValue("id")
	if !appIDRE.MatchString(id) {
		core.WriteError(w, 400, "id aplikasi tidak valid")
		return "", false
	}
	return id, true
}

func clip(s string, n int) string {
	if r := []rune(s); len(r) > n {
		return string(r[:n])
	}
	return s
}

func DockerApps(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	res := a.RunLabTimeout([]string{"docker", "app", "list"}, "", 40*time.Second)
	var in struct {
		Apps []AppInfo `json:"apps"`
	}
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &in) {
		core.WriteError(w, 502, "gagal membaca katalog aplikasi")
		return
	}
	out := []AppInfo{}
	for _, x := range in.Apps {
		if !appIDRE.MatchString(x.ID) || !appStates[x.State] {
			continue
		}
		if !appSiteRE.MatchString(x.Site) {
			x.Site = ""
		}
		if x.Ref != "" && !appRefRE.MatchString(x.Ref) {
			x.Ref = ""
		}
		x.Name, x.Desc, x.Notes = clip(x.Name, 60), clip(x.Desc, 400), clip(x.Notes, 400)
		if !appKinds[x.Kind] {
			x.Kind = "git"
		}
		if !appCats[x.Category] {
			x.Category = "other"
		}
		if !appPathRE.MatchString(x.OpenPath) || strings.Contains(x.OpenPath, "..") || strings.Contains(x.OpenPath, "//") {
			x.OpenPath = ""
		}
		if x.RAMMB < 0 || x.RAMMB > 65536 {
			x.RAMMB = 0
		}
		if x.Source != "builtin" && !srcIDRE.MatchString(x.Source) {
			x.Source = "builtin"
		}
		if x.Containers < 0 || x.Running < 0 {
			x.Containers, x.Running = 0, 0
		}
		out = append(out, x)
	}
	core.WriteJSON(w, 200, map[string]any{"apps": out})
}

func DockerAppVersions(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	id, ok := appID(w, r)
	if !ok {
		return
	}
	res := a.RunLabTimeout([]string{"docker", "app", "versions", id}, "", 110*time.Second)
	var in struct {
		Refs    []AppRef `json:"refs"`
		Current string   `json:"current"`
	}
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &in) {
		core.WriteError(w, 502, "gagal membaca daftar versi (periksa koneksi ke GitHub)")
		return
	}
	refs := []AppRef{}
	for _, x := range in.Refs {
		if appRefRE.MatchString(x.Ref) && (x.Kind == "tag" || x.Kind == "branch") {
			refs = append(refs, x)
		}
	}
	if in.Current != "" && !appRefRE.MatchString(in.Current) {
		in.Current = ""
	}
	core.WriteJSON(w, 200, map[string]any{"refs": refs, "current": in.Current})
}

func DockerAppInstall(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	id, ok := appID(w, r)
	if !ok {
		return
	}
	var in struct {
		Ref              string `json:"ref"`
		AcceptUnverified bool   `json:"accept_unverified"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !appRefRE.MatchString(in.Ref) {
		core.WriteError(w, 400, "versi tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"docker", "app", "install", id, "--ref", in.Ref}
	if in.AcceptUnverified {
		args = append(args, "--accept-unverified")
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "docker_app_install", id, args, ""))
}

func DockerAppRemove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	id, ok := appID(w, r)
	if !ok {
		return
	}
	var in struct {
		DeleteData bool   `json:"delete_data"`
		Confirm    string `json:"confirm"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.DeleteData && in.Confirm != id { // deleting data cannot be undone: the app id has to be typed again
		core.WriteError(w, 400, "ketik ulang id aplikasi untuk menghapus data")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"docker", "app", "remove", id}
	kind := "docker_app_remove"
	if in.DeleteData {
		args = append(args, "--delete-data", "--yes")
		kind = "docker_app_remove_data"
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), kind, id, args, ""))
}

// DockerAppInspect: the summary to review before installing (images, ports, volumes, names of the .env variables), from the rendered compose file.
func DockerAppInspect(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	id, ok := appID(w, r)
	if !ok {
		return
	}
	core.LabJSON(a, w, []string{"docker", "app", "inspect", id}, 90*time.Second, "gagal meninjau aplikasi")
}

// Extra catalog sources (Git repositories). Their content is third-party: lab validates it strictly, the panel only passes on values that match the pattern.
func CatalogSources(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"docker", "app", "source", "list"}, 40*time.Second, "gagal membaca sumber katalog")
}

func CatalogSourceAdd(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		URL string `json:"url"`
		ID  string `json:"id"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !srcURLRE.MatchString(in.URL) || strings.Contains(in.URL, "@") || strings.Contains(in.URL, "..") {
		core.WriteError(w, 400, "URL tidak valid: wajib https, tanpa kredensial")
		return
	}
	args := []string{"docker", "app", "source", "add", in.URL}
	if in.ID != "" {
		if !srcIDRE.MatchString(in.ID) {
			core.WriteError(w, 400, "id sumber tidak valid")
			return
		}
		args = append(args, "--id", in.ID)
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Mu.Lock()
	res := a.RunLabTimeout(args, "", 330*time.Second)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "catalog_source_add", in.URL, res)
}

func CatalogSourceAction(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	id, act := r.PathValue("id"), r.PathValue("action")
	if !srcIDRE.MatchString(id) || (act != "sync" && act != "remove") {
		core.WriteError(w, 400, "permintaan tidak valid")
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Mu.Lock()
	res := a.RunLabTimeout([]string{"docker", "app", "source", act, id}, "", 330*time.Second)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "catalog_source_"+act, id, res)
}
