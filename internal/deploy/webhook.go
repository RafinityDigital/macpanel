package deploy

import (
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/store"
)

var branchRE = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$`)

func branchOK(b string) bool {
	return branchRE.MatchString(b) && !strings.Contains(b, "..") && !strings.HasSuffix(b, "/") && !strings.HasSuffix(b, ".lock") && !strings.Contains(b, "//")
}

func HookGet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	if ss.Role == "viewer" {
		core.WriteError(w, 403, "akun hanya-baca tidak bisa membuka ini. Minta admin, atau orang yang perannya boleh mengurusnya")
		return
	}
	h := a.Store.GetHook(name)
	if h == nil {
		core.WriteJSON(w, 200, map[string]any{"configured": false, "public": hookAddress(a, name)})
		return
	}
	core.WriteJSON(w, 200, map[string]any{"configured": true, "enabled": h.Enabled, "branch": h.Branch, "steps": h.Steps, "last_at": h.LastAt, "last_result": h.LastResult, "public": hookAddress(a, name)})
}

// hookAddress: where GitHub reaches the receiver for this site. "" = the public webhook is off; nil = could not be read, and the rest of the card still works.
func hookAddress(a *core.App, name string) *string {
	d, ok := core.ReadPublicDomain(a, 10*time.Second)
	if !ok {
		return nil
	}
	url := ""
	if d.Hook.On && d.Hook.URL != "" {
		url = d.Hook.URL + name
	}
	return &url
}

func HookSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok || !a.NotForCopy(w, name) {
		return
	}
	var in struct {
		Enabled bool
		Branch  string
		Steps   []string
		Rotate  bool
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !branchOK(in.Branch) {
		core.WriteError(w, 400, "nama branch tidak valid")
		return
	}
	if !stepsOK(w, in.Steps) || !a.RequireStepUp(w, ss) {
		return
	}
	h := a.Store.GetHook(name)
	newSecret := ""
	if h == nil || in.Rotate {
		b := make([]byte, 32)
		if _, err := rand.Read(b); err != nil {
			core.WriteError(w, 500, "gagal membuat secret")
			return
		}
		newSecret = hex.EncodeToString(b)
		enc, err := crypto.Seal(a.Key, []byte(newSecret))
		if err != nil {
			core.WriteError(w, 500, "gagal menyimpan secret")
			return
		}
		if h == nil {
			h = &store.Hook{Site: name}
		}
		h.SecretEnc = enc
	}
	h.Branch, h.Steps, h.Enabled = in.Branch, in.Steps, in.Enabled
	if err := a.Store.PutHook(h); err != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	act := "hook_update"
	if newSecret != "" {
		act = "hook_secret_new"
	}
	a.Store.Audit(ss.User, act, name+" branch "+in.Branch, a.ClientIP(r), a.Now())
	out := map[string]any{"saved": true}
	if newSecret != "" {
		out["secret"] = newSecret // the only time the secret is shown
	}
	core.WriteJSON(w, 200, out)
}

func HookDel(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok || !a.NotForCopy(w, name) {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	if !a.Store.DeleteHook(name) {
		core.WriteError(w, 404, "webhook belum diatur")
		return
	}
	a.Store.Audit(ss.User, "hook_delete", name, a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"deleted": true})
}

var hookSeenMu sync.Mutex

var hookSeen = map[string]time.Time{}

const HookMaxBody = 1 << 20

// hookReplay: the same delivery within the last hour. id = its signature, not X-GitHub-Delivery: that header is not signed, so a delivery that was intercepted
// once could be repeated with a new number, or with no number at all.
func hookReplay(id string, now time.Time) bool {
	hookSeenMu.Lock()
	defer hookSeenMu.Unlock()
	for k, t := range hookSeen {
		if now.Sub(t) > time.Hour {
			delete(hookSeen, k)
		}
	}
	if _, dup := hookSeen[id]; dup {
		return true
	}
	if len(hookSeen) < 2000 {
		hookSeen[id] = now
	}
	return false
}

// HookHandler serves only POST /hook/{site}. There is no session; an HMAC-SHA256 signature (GitHub format) proves that the request is valid. The first call for
// a panel also resumes the pushes that were unfinished when the panel last stopped.
func HookHandler(a *core.App) http.Handler {
	hooksOf(a).resumeOnce(a)
	mux := http.NewServeMux()
	mux.HandleFunc("POST /hook/{site}", func(w http.ResponseWriter, r *http.Request) { hookRecv(a, w, r) })
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) { http.NotFound(w, r) })
	return mux
}

func hookReply(w http.ResponseWriter, code int, v map[string]any) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(code)
	json.NewEncoder(w).Encode(v)
}

func hookRecv(a *core.App, w http.ResponseWriter, r *http.Request) {
	site, ip := r.PathValue("site"), a.ClientIP(r)
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, HookMaxBody))
	if err != nil {
		hookReply(w, 413, map[string]any{"error": "terlalu besar"})
		return
	}
	// Only invalid deliveries are rate limited. A correct signature is always accepted: anyone can make GitHub send a forged webhook to this address from the
	// same IP as a real delivery, and a 256-bit secret cannot be guessed.
	notFound := func(why string) {
		if !a.RejectHook(ip) {
			hookReply(w, 429, map[string]any{"error": "terlalu banyak percobaan"})
			return
		}
		a.Store.Audit("webhook", "hook_reject", store.Clean(site, 40)+" "+why, ip, a.Now())
		hookReply(w, 404, map[string]any{"error": "tidak ditemukan"})
	}
	var h *store.Hook
	all, _ := a.Copies() // cannot be read: no copies, so nothing happens to them
	if _, copied := all.By[site]; !copied && core.SiteRE.MatchString(site) && !core.ProtectedSites[site] {
		h = a.Store.GetHook(site) // a copy has no webhook of its own; it follows the one of its parent
	}
	copies := []string{}
	if all.Auto(site) {
		copies = all.Of(site)
	}
	secret := []byte("tidak-ada-secret-dummy-untuk-waktu-sama")
	if h != nil && (h.Enabled || len(copies) > 0) {
		if s, err := crypto.Open(a.Key, h.SecretEnc); err == nil {
			secret = s
		} else {
			h = nil
		}
	} else {
		h = nil
	}
	mac := hmac.New(sha256.New, secret)
	mac.Write(body)
	want := "sha256=" + hex.EncodeToString(mac.Sum(nil))
	got := r.Header.Get("X-Hub-Signature-256")
	if h == nil {
		notFound("tidak ada/nonaktif")
		return
	}
	if !hmac.Equal([]byte(got), []byte(want)) {
		notFound("tanda tangan salah")
		return
	}
	switch r.Header.Get("X-GitHub-Event") {
	case "ping":
		hookReply(w, 200, map[string]any{"ok": "pong"})
		return
	case "push":
	default:
		hookReply(w, 202, map[string]any{"ignored": "event"})
		return
	}
	var p struct {
		Ref        string `json:"ref"`
		Deleted    bool   `json:"deleted"`
		After      string `json:"after"`
		Repository struct {
			FullName string `json:"full_name"`
		} `json:"repository"`
	}
	if json.Unmarshal(body, &p) != nil {
		hookReply(w, 400, map[string]any{"error": "payload bukan JSON"})
		return
	}
	branch, isBranch := strings.CutPrefix(p.Ref, "refs/heads/")
	copies = slices.DeleteFunc(copies, func(name string) bool { return !isBranch || all.By[name].Branch != branch })
	if len(copies) > 0 && !sameRepo(a, copies[0], p.Repository.FullName) {
		a.SetOtherRepo(site, store.Clean(p.Repository.FullName, 100)+" ") // the space: a payload without a name is not the right one either
		copies = nil
	} else if len(copies) > 0 {
		a.SetOtherRepo(site, "")
	}
	for _, name := range copies {
		a.SetCopyGone(name, p.Deleted)
	}
	main := h.Enabled && isBranch && branch == h.Branch
	if p.Deleted || !main && len(copies) == 0 { // no copy is ever made here: that takes a person
		hookReply(w, 202, map[string]any{"ignored": "branch"})
		return
	}
	// Before hookReplay: a redelivery after the site is active again must still run.
	if _, err := os.Stat(a.SiteFile(site)); err != nil {
		main = false
	}
	copies = slices.DeleteFunc(copies, func(name string) bool { _, paused := a.SiteConf(name); return paused })
	if !main && len(copies) == 0 {
		hookReply(w, 202, map[string]any{"ignored": "situs dijeda atau sudah dihapus"})
		return
	}
	if hookReplay(got, a.Now()) {
		hookReply(w, 202, map[string]any{"ignored": "pengiriman ganda"})
		return
	}
	push := hookPush{Branch: branch, Commit: shortCommit(p.After), IP: ip, At: a.Now().Unix()}
	out := map[string]any{}
	if main {
		out = hooksOf(a).push(a, site, push)
	}
	updates := map[string]any{}
	for _, name := range copies {
		updates[name] = hooksOf(a).push(a, name, push)
	}
	if len(updates) > 0 {
		out["copies"] = updates
	}
	hookReply(w, 202, out)
}

// sameRepo: the push is about the repository that this copy is updated from, which is the one of its parent. The signature already says who sent it; this catches
// one secret that is used for two repositories with a branch of the same name.
func sameRepo(a *core.App, name, repo string) bool {
	b, err := os.ReadFile(filepath.Join(a.Wwwroot, name, ".git/config"))
	if err != nil || repo == "" {
		return false
	}
	return strings.EqualFold(repoPath(originURL(string(b))), repo)
}

// originURL is `git config --get remote.origin.url`, without a process for every push.
func originURL(conf string) string {
	url, here := "", false
	for _, l := range strings.Split(conf, "\n") {
		l = strings.TrimSpace(l)
		if strings.HasPrefix(l, "[") {
			here = l == `[remote "origin"]`
		} else if k, v, ok := strings.Cut(l, "="); ok && here && strings.EqualFold(strings.TrimSpace(k), "url") {
			url = strings.TrimSpace(v)
		}
	}
	return url
}

// remoteRE: the path in https://host/path, git@host:path and ssh://git@host/path. Same as remote() in cli/labcli/gitrepo.py.
var remoteRE = regexp.MustCompile(`^(?:https?://(?:[^@/\s]+@)?|ssh://(?:[^@/\s]+@)?|(?:[^@/\s:]+@)?)[A-Za-z0-9.-]+(?::[0-9]+)?[:/]([A-Za-z0-9._~/-]+)$`)

func repoPath(url string) string {
	m := remoteRE.FindStringSubmatch(url)
	if m == nil {
		return ""
	}
	return strings.TrimSuffix(strings.Trim(m[1], "/"), ".git")
}
