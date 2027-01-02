package core

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/RafinityDigital/macpanel/internal/store"
)

func StatDir(p string) (bool, error) {
	fi, err := os.Stat(p)
	if err != nil {
		return false, err
	}
	return fi.IsDir(), nil
}

func IntParam(w http.ResponseWriter, s string, lo, hi int) (int, bool, bool) {
	if s == "" {
		return 0, false, true
	}
	n, err := strconv.Atoi(s)
	if err != nil || n < lo || n > hi || strconv.Itoa(n) != s {
		WriteError(w, 400, "angka di luar batas")
		return 0, false, false
	}
	return n, true, true
}

// DisplayName tidies the full name of an account: plain text of at most 40 characters. bad says what is wrong with it, "" when nothing is.
func DisplayName(in string) (name, bad string) {
	name = strings.TrimSpace(in)
	if utf8.RuneCountInString(name) > 40 {
		return "", "nama tampilan maksimal 40 karakter"
	}
	if strings.ContainsFunc(name, func(r rune) bool { return unicode.IsControl(r) || r == '<' || r == '>' }) {
		return "", "nama tampilan tidak boleh berisi karakter kontrol atau < >"
	}
	return name, ""
}

var RuntimeTools = map[string]bool{"node": true, "go": true, "python": true, "pnpm": true}

func AdminOnly(w http.ResponseWriter, ss *store.Session) bool {
	if !HumanOnly(w, ss) {
		return false
	}
	if ss.Role != "admin" {
		WriteError(w, 403, "hanya admin")
		return false
	}
	return true
}

// ParseLabJSON reads JSON from the output of lab (stdout and stderr combined): it starts at the first '{'.
func ParseLabJSON(out string, v any) bool {
	i := strings.Index(out, "{")
	if i < 0 {
		return false
	}
	return json.NewDecoder(strings.NewReader(out[i:])).Decode(v) == nil
}

func SortedKeys(m map[string]string) []string {
	out := make([]string, 0, len(m))
	for k := range m {
		out = append(out, k)
	}
	for i := 1; i < len(out); i++ {
		for j := i; j > 0 && out[j] < out[j-1]; j-- {
			out[j], out[j-1] = out[j-1], out[j]
		}
	}
	return out
}

// Local returns the state of one domain in this App: created once per App and safe for concurrent use. Domains do not add fields to App; they keep their own
// state here.
func Local[T any](a *App, key string) *T {
	v, _ := a.ext.LoadOrStore(key, new(T))
	return v.(*T)
}

func (a *App) SiteFile(name string) string { return filepath.Join(a.SitesDir, name+".conf") }

// SiteConf is the config file of a site, also while it is paused: pausing renames <name>.conf to <name>.conf.disabled, which nginx does not load. When both
// exist, the active one counts. Without either it is the path of the active one, which then cannot be read.
func (a *App) SiteConf(name string) (path string, paused bool) {
	on := a.SiteFile(name)
	if _, err := os.Stat(on); err != nil {
		if _, err := os.Stat(on + ".disabled"); err == nil {
			return on + ".disabled", true
		}
	}
	return on, false
}

// SiteParam checks the site in the path of a route that changes something, or that needs the site to be active. A paused site is a 404 here.
// own: refuse the sites of the system as well.
func (a *App) SiteParam(w http.ResponseWriter, r *http.Request, own bool) (string, bool) {
	return siteParam(w, r, own, a.SiteFile)
}

// SiteRead is SiteParam for a route that only reads: a paused site keeps its log, its visits and its settings.
func (a *App) SiteRead(w http.ResponseWriter, r *http.Request, own bool) (string, bool) {
	return siteParam(w, r, own, func(name string) string { f, _ := a.SiteConf(name); return f })
}

func siteParam(w http.ResponseWriter, r *http.Request, own bool, conf func(string) string) (string, bool) {
	name := r.PathValue("name")
	if !SiteRE.MatchString(name) {
		WriteError(w, 400, "nama situs tidak valid")
		return "", false
	}
	if _, err := os.Stat(conf(name)); err != nil {
		WriteError(w, 404, "situs tidak ada")
		return "", false
	}
	if own && ProtectedSites[name] {
		WriteError(w, 400, "situs sistem hanya bisa dilihat, tidak diubah dari panel")
		return "", false
	}
	return name, true
}

var LogN = regexp.MustCompile(`^[0-9]{1,3}$`)
