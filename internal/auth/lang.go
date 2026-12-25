package auth

import (
	"net/http"
	"regexp"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Language code: two or three lowercase letters, optionally with a region (e.g. id, en, pt-br). The list of languages that are really available is in the UI; the server
// only checks the form, so a new language needs no change in the server.
var langRE = regexp.MustCompile(`^[a-z]{2,3}(-[a-z]{2,4})?$`)

func MyLang(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Lang string `json:"lang"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Lang != "" && !langRE.MatchString(in.Lang) {
		core.WriteError(w, 400, "kode bahasa tidak valid")
		return
	}
	if !a.Store.SetLang(ss.User, in.Lang) {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	core.WriteJSON(w, 200, map[string]any{"lang": in.Lang})
}
