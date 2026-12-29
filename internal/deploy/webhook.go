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
	"regexp"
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
	name, ok := a.SiteParam(w, r, false)
	if !ok {
		return
	}
	if ss.Role == "viewer" {
		core.WriteError(w, 403, "hanya admin")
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
	if !ok {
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
	if !ok {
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
	if core.SiteRE.MatchString(site) && !core.ProtectedSites[site] {
		h = a.Store.GetHook(site)
	}
	secret := []byte("tidak-ada-secret-dummy-untuk-waktu-sama")
	if h != nil && h.Enabled {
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
		Ref     string `json:"ref"`
		Deleted bool   `json:"deleted"`
		After   string `json:"after"`
	}
	if json.Unmarshal(body, &p) != nil {
		hookReply(w, 400, map[string]any{"error": "payload bukan JSON"})
		return
	}
	if p.Deleted || p.Ref != "refs/heads/"+h.Branch {
		hookReply(w, 202, map[string]any{"ignored": "branch"})
		return
	}
	if _, err := os.Stat(a.SiteFile(site)); err != nil { // before hookReplay: a redelivery after the site is active again must still run
		hookReply(w, 202, map[string]any{"ignored": "situs dijeda atau sudah dihapus"})
		return
	}
	if hookReplay(got, a.Now()) {
		hookReply(w, 202, map[string]any{"ignored": "pengiriman ganda"})
		return
	}
	hooksOf(a).push(a, w, h, hookPush{Branch: h.Branch, Commit: shortCommit(p.After), IP: ip, At: a.Now().Unix()})
}
