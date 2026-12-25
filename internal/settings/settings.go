package settings

import (
	"errors"
	"net/http"
	"regexp"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/version"
)

var NameRE19 = regexp.MustCompile(`^[\p{L}\p{N}][\p{L}\p{N} _.&'-]{0,39}$`)

var Themes = map[string]bool{"system": true, "light": true, "dark": true}

func publicSettings(a *core.App) map[string]any {
	return map[string]any{"name": a.Store.Setting("panel_name", store.DefaultName), "theme": a.Store.Setting("theme", "system")}
}

// addVersion adds the installed release, for signed-in users only. The login page does not reveal it to visitors.
func addVersion(m map[string]any) {
	m["version"], m["commit"], m["built"] = version.Version, version.Commit, version.Built
}

func PanelSettingsPublic(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	m := publicSettings(a)
	if ss := a.Session(r); ss != nil && ss.Stage == "full" { // public route: Wrap does not read the session
		addVersion(m)
	}
	core.WriteJSON(w, 200, m)
}

func PanelSettingsGet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	m := publicSettings(a)
	addVersion(m)
	m["can_edit"] = ss.Role == "admin"
	core.WriteJSON(w, 200, m)
}

func PanelSettingsSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Name, Theme *string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if ss.Role != "admin" {
		core.WriteError(w, 403, "hanya admin")
		return
	}
	if in.Name == nil && in.Theme == nil {
		core.WriteError(w, 400, "tidak ada yang diubah")
		return
	}
	// Everything is checked first and only then saved: a rejected request changes nothing.
	if in.Name != nil && !NameRE19.MatchString(strings.TrimSpace(*in.Name)) {
		core.WriteError(w, 400, "nama panel: 1-40 karakter (huruf, angka, spasi, _ . & ' -)")
		return
	}
	if in.Theme != nil && !Themes[*in.Theme] {
		core.WriteError(w, 400, "tema: system, light, atau dark")
		return
	}
	var ch []string
	var err error
	if in.Name != nil {
		n := strings.TrimSpace(*in.Name)
		err = a.Store.SetSetting("panel_name", n)
		ch = append(ch, "nama="+n)
	}
	if in.Theme != nil {
		err = errors.Join(err, a.Store.SetSetting("theme", *in.Theme))
		ch = append(ch, "tema="+*in.Theme)
	}
	if err != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	a.Store.Audit(ss.User, "settings_change", strings.Join(ch, " "), a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, publicSettings(a))
}
