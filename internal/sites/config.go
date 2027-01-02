package sites

import (
	"crypto/x509"
	"encoding/pem"
	"errors"
	"net/http"
	"os"
	"path/filepath"
	"strconv"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/store"
)

func SettingsGet(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	st, err := readSite(a, name)
	if err != nil {
		core.WriteError(w, 404, err.Error())
		return
	}
	_, paused := a.SiteConf(name)
	all, _ := a.Copies()
	_, noEnv := envPath(a, name) // any other error is about a folder that is there, and the .env tab says which
	core.WriteJSON(w, 200, map[string]any{"name": name, "kind": st.Kind, "model": st.Model, "system": core.ProtectedSites[name], "paused": paused, "laravel": isLaravel(a, name), "folder": !errors.Is(noEnv, errNoFolder), "copy": copyOf(all, name)})
}

// isLaravel: the project folder of this PHP site has artisan, so the page can offer its queue.
func isLaravel(a *core.App, name string) bool {
	conf, _ := a.SiteConf(name)
	b, err := os.ReadFile(conf)
	if err != nil {
		return false
	}
	info := siteInfo(a, name, string(b))
	_, dir := siteDirs(a, name, info)
	if dir == "" || !core.ValidPHP(info.PHP) {
		return false
	}
	st, err := os.Lstat(filepath.Join(dir, "artisan"))
	return err == nil && st.Mode().IsRegular()
}

func SettingsSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok || !a.NotForCopy(w, name) {
		return
	}
	var in struct {
		Model
		Replace bool `json:"replace"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	st, err := readSite(a, name)
	if err != nil {
		core.WriteError(w, 404, err.Error())
		return
	}
	if st.Kind == "kustom" {
		core.WriteError(w, 400, "situs ini memakai config kustom; ubah lewat editor config")
		return
	}
	if st.Kind == "custom" && !in.Replace {
		core.WriteError(w, 409, "config sudah diedit manual; kirim replace=true untuk menimpanya (versi lama tersimpan)")
		return
	}
	m := in.Model
	if m.Mode == "" {
		core.WriteError(w, 400, "mode wajib diisi")
		return
	}
	content, err := Generate(a, name, m)
	if err != nil {
		core.WriteError(w, map[bool]int{true: 409, false: 400}[errors.Is(err, errBoxRecord)], err.Error())
		return
	}
	for _, al := range m.Aliases {
		if aliasConflict(a, name, al) {
			core.WriteError(w, 409, "domain "+al+" sudah dipakai situs lain")
			return
		}
	}
	if !operatorConfOK(a, w, ss, name, st.Content, content) {
		return
	}
	// Another kind, folder or port leads the address of the site to something else, as in the config editor, so that asks for the password (a token: for full).
	if !samePlace(a, st.Info, siteInfo(a, name, content)) && !a.RequireStepUp(w, ss) {
		return
	}
	if la := localAliases(a, m.Aliases); len(la) > 0 { // the certificate must contain every name before nginx is reloaded
		if res := a.Mutate(append([]string{"site", "cert", name}, la...), ""); res.Code != 0 {
			core.WriteError(w, 500, "gagal membuat sertifikat untuk domain tambahan: "+core.Scrub(res.Out))
			return
		}
	}
	if err := CheckConf(a, name, content); err != nil { // safety belt: the template output must pass the same policy
		core.WriteError(w, 500, "template menghasilkan config yang ditolak kebijakan: "+err.Error())
		return
	}
	if res, ok := applyConf(a, w, ss, name, st.Content, content, "pengaturan"); ok {
		a.Record(w, ss, a.ClientIP(r), "site_settings", name, res)
	}
}

// samePlace: the same kind of site, and the same folder or port.
func samePlace(a *core.App, was, now SiteInfo) bool {
	return was.Mode == now.Mode && (was.Target == now.Target || was.Target != "" && resolved(was.Target) == resolved(now.Target))
}

func ConfigGet(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	conf, _ := a.SiteConf(name)
	b, _ := os.ReadFile(conf)
	core.WriteJSON(w, 200, map[string]any{"name": name, "content": string(b), "sha": crypto.Sha256hex(string(b)), "system": core.ProtectedSites[name], "versions": a.Store.Versions(name)})
}

func ConfigSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok || !a.NotForCopy(w, name) {
		return
	}
	var in struct{ Content, SHA string }
	if !core.DecodeJSONLimit(w, r, &in, 2*maxConfSize+1024) { // JSON makes it larger (escapes); the parser still limits the real content to maxConfSize
		return
	}
	cur, _ := os.ReadFile(a.SiteFile(name))
	if in.SHA != crypto.Sha256hex(string(cur)) {
		core.WriteError(w, 409, "config berubah sejak dibuka; muat ulang")
		return
	}
	if err := CheckConf(a, name, in.Content); err != nil {
		core.WriteError(w, 400, "ditolak kebijakan: "+err.Error())
		return
	}
	if !operatorConfOK(a, w, ss, name, string(cur), in.Content) || !a.RequireStepUp(w, ss) {
		return
	}
	if res, ok := applyConf(a, w, ss, name, string(cur), in.Content, "editor config"); ok {
		a.Record(w, ss, a.ClientIP(r), "site_config", name, res)
	}
}

func Restore(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok || !a.NotForCopy(w, name) {
		return
	}
	var in struct{ ID int64 }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	cur, _ := os.ReadFile(a.SiteFile(name))
	c, found := a.Store.VersionContent(name, in.ID)
	if !found {
		core.WriteError(w, 404, "versi tidak ada")
		return
	}
	c = toBox(a, name, errorPagesFirst(a, c))
	if err := CheckConf(a, name, c); err != nil {
		core.WriteError(w, 400, "versi itu ditolak kebijakan saat ini: "+err.Error())
		return
	}
	if !operatorConfOK(a, w, ss, name, string(cur), c) || !a.RequireStepUp(w, ss) {
		return
	}
	id := strconv.FormatInt(in.ID, 10)
	if res, ok := applyConf(a, w, ss, name, string(cur), c, "pulihkan versi "+id); ok {
		a.Record(w, ss, a.ClientIP(r), "site_restore", name+"#"+id, res)
	}
}

func SSLGet(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	host := name + "." + a.TLD
	b, err := os.ReadFile(a.CertDir + "/" + host + ".pem")
	if err != nil {
		core.WriteJSON(w, 200, map[string]any{"host": host, "exists": false})
		return
	}
	blk, _ := pem.Decode(b)
	if blk == nil {
		core.WriteError(w, 500, "sertifikat tidak terbaca")
		return
	}
	c, err := x509.ParseCertificate(blk.Bytes)
	if err != nil {
		core.WriteError(w, 500, "sertifikat tidak valid")
		return
	}
	days := int(c.NotAfter.Sub(a.Now()).Hours() / 24)
	core.WriteJSON(w, 200, map[string]any{"host": host, "exists": true, "issuer": c.Issuer.CommonName, "dns": c.DNSNames,
		"not_before": c.NotBefore.Unix(), "not_after": c.NotAfter.Unix(), "days_left": days, "expired": days < 0,
		"note": "Sertifikat lokal (mkcert) untuk domain ." + a.TLD + ". Let's Encrypt tidak berlaku untuk ." + a.TLD + "."})
}

func SSLRenew(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, false)
	if !ok {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"site", "cert", name}
	if st, err := readSite(a, name); err == nil && st.Model != nil {
		args = append(args, localAliases(a, st.Model.Aliases)...)
	}
	a.Record(w, ss, a.ClientIP(r), "ssl_renew", name, a.Mutate(args, ""))
}
