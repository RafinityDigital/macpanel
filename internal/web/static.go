package web

import (
	"mime"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// Only known files are served: no folder listing, no traversal, no dotfiles.
var assetRE = regexp.MustCompile(`^/assets/[A-Za-z0-9][A-Za-z0-9._-]{0,120}$`)

var staticTop = map[string]bool{
	"/index.html": true, "/favicon.svg": true, "/theme.js": true,
	"/manifest.webmanifest": true, "/icon-180.png": true, "/icon-192.png": true, "/icon-512.png": true, // the panel on the home screen of a phone
}

var extType = map[string]string{
	".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
	".woff2": "font/woff2", ".woff": "font/woff", ".html": "text/html; charset=utf-8", ".png": "image/png", ".webmanifest": "application/manifest+json",
}

func ServeStatic(a *core.App, w http.ResponseWriter, r *http.Request) {
	core.SecHeaders(w)
	if r.Method != http.MethodGet && r.Method != http.MethodHead {
		core.WriteError(w, 405, "method not allowed")
		return
	}
	p := r.URL.Path
	if p == "/" {
		p = "/index.html"
	}
	if a.UIDir == "" || !(staticTop[p] || assetRE.MatchString(p)) || strings.Contains(p, "..") {
		core.WriteJSON(w, 404, map[string]string{"error": "not found"})
		return
	}
	f, err := os.Open(filepath.Join(a.UIDir, filepath.FromSlash(p)))
	if err != nil {
		core.WriteJSON(w, 404, map[string]string{"error": "not found"})
		return
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil || !st.Mode().IsRegular() {
		core.WriteJSON(w, 404, map[string]string{"error": "not found"})
		return
	}
	ct := extType[strings.ToLower(filepath.Ext(p))]
	if ct == "" {
		ct = mime.TypeByExtension(filepath.Ext(p))
	}
	if ct == "" {
		ct = "application/octet-stream"
	}
	w.Header().Set("Content-Type", ct)
	if strings.HasPrefix(p, "/assets/") { // the file name contains a content hash: safe to cache for a long time
		w.Header().Set("Cache-Control", "public, max-age=31536000, immutable")
	}
	http.ServeContent(w, r, "", st.ModTime(), f)
}
