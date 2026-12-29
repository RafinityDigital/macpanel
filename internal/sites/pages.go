package sites

import (
	"encoding/json"
	"maps"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// The pages that nginx shows for a site: maintenance mode, and HTML of the owner for 403, 404, 502 and 503. `macpanel pages` writes them (cli/labcli/sitepages.py);
// reading its settings file here saves a process for every site in the list.

const (
	maxPageHTML = 64 << 10 // the same limits as in cli/labcli/pages.py
	maxPageNote = 300
)

var pageCode = regexp.MustCompile(`^(?:403|404|502|503)$`)

type sitePages struct {
	Maint bool              `json:"maint"`
	Note  string            `json:"note"`
	HTML  map[string]string `json:"html"`
}

// guardFile reads the file of `macpanel waf` like lab does: a value of the wrong kind is left out, and everything next to it stays.
func guardFile[T any](a *core.App) (T, bool) {
	var l core.Lenient[T]
	b, err := os.ReadFile(filepath.Join(a.NginxDir, "guard", "guard.json"))
	if err != nil || json.Unmarshal(b, &l) != nil {
		return l.V, false
	}
	return l.V, true
}

func readPages(a *core.App) map[string]sitePages {
	d, ok := guardFile[struct {
		Pages map[string]sitePages `json:"pages"`
	}](a)
	if !ok {
		return nil
	}
	for _, p := range d.Pages {
		maps.DeleteFunc(p.HTML, func(code, html string) bool { return !pageCode.MatchString(code) || html == "" })
	}
	return d.Pages
}

// wafMode: what the WAF does with this site: log, block or off. "" = not known.
func wafMode(a *core.App, name string) string {
	d, ok := guardFile[struct {
		Sites map[string]struct {
			Mode string `json:"mode"`
		} `json:"sites"`
	}](a)
	if !ok {
		return ""
	}
	if m := d.Sites[name].Mode; m == "block" || m == "off" {
		return m
	}
	return "log" // what lab does with a site that has no settings of its own
}

// PagesGet: public tells whether anybody but the owner can see the site now; without that, maintenance mode has no visitors.
func PagesGet(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	p := readPages(a)[name]
	if p.HTML == nil {
		p.HTML = map[string]string{}
	}
	_, err := os.Stat(filepath.Join(a.NginxDir, "public", "public-"+name+".conf"))
	core.WriteJSON(w, 200, map[string]any{"maint": p.Maint, "note": p.Note, "html": p.HTML, "public": err == nil, "max": maxPageHTML, "note_max": maxPageNote})
}

func PagesMaintenance(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct {
		On   bool
		Note string
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	in.Note = strings.TrimSpace(strings.ReplaceAll(in.Note, "\r\n", "\n"))
	if utf8.RuneCountInString(in.Note) > maxPageNote || strings.ContainsFunc(in.Note, func(c rune) bool { return c != '\n' && unicode.IsControl(c) }) {
		core.WriteError(w, 400, "teks perawatan maksimal 300 karakter biasa")
		return
	}
	if in.On && !a.RequireStepUp(w, ss) {
		return
	}
	state := map[bool]string{true: "on", false: "off"}[in.On]
	a.Record(w, ss, a.ClientIP(r), "site_maintenance", state+" "+name, a.Mutate([]string{"pages", "maintenance", name, state, "--note-stdin"}, in.Note))
}

// PagesSet: an empty html brings the built-in page back.
func PagesSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteParam(w, r, true)
	if !ok {
		return
	}
	var in struct{ Code, HTML string }
	if !core.DecodeJSONLimit(w, r, &in, 6*maxPageHTML) { // JSON makes it larger (escapes)
		return
	}
	in.HTML = strings.TrimSpace(in.HTML)
	switch {
	case !pageCode.MatchString(in.Code):
		core.WriteError(w, 400, "halaman: 403, 404, 502, atau 503")
		return
	case len(in.HTML) > maxPageHTML:
		core.WriteError(w, 400, "halaman terlalu besar (maksimal 64 KB); taruh gambar di alamat lain")
		return
	case in.HTML != "" && (!strings.Contains(in.HTML, "<") || !utf8.ValidString(in.HTML) || strings.ContainsRune(in.HTML, 0)):
		core.WriteError(w, 400, "isinya bukan HTML")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	act := "set"
	if in.HTML == "" {
		act = "reset"
	}
	a.Record(w, ss, a.ClientIP(r), "site_page", act+" "+in.Code+" "+name, a.Mutate([]string{"pages", act, name, in.Code}, in.HTML))
}
