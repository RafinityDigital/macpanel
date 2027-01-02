package deploy

import (
	"net/http"
	"regexp"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// MacPanel's deploy key for private repositories, git server fingerprints, and the first-time setup of a Laravel project. The panel never reads the private key.

var gitHostRE = regexp.MustCompile(`^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$`)

var fingerprintRE = regexp.MustCompile(`^SHA256:[A-Za-z0-9+/]{43}$`)

// labMsg is the message from `lab`, which already names the cause and the next step; "" when it is empty or too long to show.
func labMsg(out string) string {
	msg, _ := core.CutName(core.Scrub(out))
	if len(msg) > 300 {
		return ""
	}
	return msg
}

func keyArgs(site string, more ...string) []string {
	args := append([]string{"deploy", "key", "--json"}, more...)
	if site != "" {
		args = append(args, "--site", site)
	}
	return args
}

func KeyGet(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	site := r.URL.Query().Get("site")
	if site != "" && !core.SiteRE.MatchString(site) {
		core.WriteError(w, 400, "nama situs tidak valid")
		return
	}
	core.LabJSON(a, w, keyArgs(site), 20*time.Second, "gagal membaca kunci deploy")
}

// KeyCreate makes a key if there is none; an existing key is never replaced. Only the public key is returned.
func KeyCreate(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Site string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Site != "" && !core.SiteRE.MatchString(in.Site) {
		core.WriteError(w, 400, "nama situs tidak valid")
		return
	}
	out, ok := a.LabSecret(w, keyArgs(in.Site, "--create"), "")
	if !ok {
		return
	}
	a.Store.Audit(ss.User, "deploy_key", in.Site, a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, out)
}

// HostCheck asks a git server for its key. It is a POST because it connects to an address the caller chose: read-only accounts must not use it.
func HostCheck(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	var in struct{ Host string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !gitHostRE.MatchString(in.Host) || strings.Contains(in.Host, "..") {
		core.WriteError(w, 400, "nama server tidak valid")
		return
	}
	res := a.RunLabTimeout([]string{"deploy", "host", in.Host, "--json"}, "", 45*time.Second)
	var out map[string]any
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &out) {
		msg := labMsg(res.Out)
		if msg == "" {
			msg = "gagal membaca sidik jari server"
		}
		core.WriteError(w, 502, msg)
		return
	}
	core.WriteJSON(w, 200, out)
}

func HostAccept(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Host, Fingerprint string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !gitHostRE.MatchString(in.Host) || strings.Contains(in.Host, "..") || !fingerprintRE.MatchString(in.Fingerprint) {
		core.WriteError(w, 400, "nama server atau sidik jarinya tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "deploy_host", in.Host+" "+in.Fingerprint, a.Mutate([]string{"deploy", "host", in.Host, "--accept", in.Fingerprint}, ""))
}

// UseKey picks the key git pull uses for a site: MacPanel's deploy key or the Mac owner's own SSH key.
func UseKey(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok || !a.NotForCopy(w, name) {
		return
	}
	var in struct{ Use string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Use != "deploy" && in.Use != "account" {
		core.WriteError(w, 400, "kunci: deploy atau account")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "deploy_use_key", name+" "+in.Use, a.Mutate([]string{"deploy", "use-key", name, in.Use}, ""))
}

func LaravelStatus(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteParam(w, r, false)
	if !ok || !a.NotForCopy(w, name) {
		return
	}
	res := a.RunLab([]string{"laravel", "status", name}, "")
	var out map[string]any
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &out) {
		msg := labMsg(res.Out)
		if msg == "" {
			msg = "gagal membaca keadaan proyek Laravel"
		}
		core.WriteError(w, 502, msg)
		return
	}
	core.WriteJSON(w, 200, out)
}

var laravelDB = map[string]bool{"": true, "mariadb": true, "mysql": true, "pgsql": true}

// LaravelSetup runs the project's own composer scripts and migrations, so it asks for the password again, like a deploy.
func LaravelSetup(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok || !a.NotForCopy(w, name) {
		return
	}
	var in struct{ DB string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !laravelDB[in.DB] {
		core.WriteError(w, 400, "database: mariadb, mysql, atau pgsql")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"laravel", "setup", name}
	if in.DB != "" {
		args = append(args, "--db", in.DB)
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "laravel_setup", name, core.OnlyDBs(ss, args...), ""))
}
