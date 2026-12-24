package docs

import (
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Dokumentasi: berkas Markdown di <root>/docs. Hanya dibaca; nama berkas dibatasi pola, ukuran dibatasi.
var docNameRE = regexp.MustCompile(`^\d\d-[a-z0-9-]{1,60}\.md$`)

const (
	DocMaxBytes = 400 << 10
	DocMaxFiles = 40
)

type DocItem struct {
	Name    string `json:"name"`
	Title   string `json:"title"`
	Content string `json:"content"`
}

var docLangRE = regexp.MustCompile(`^[a-z]{2}$`)

// docsDir memilih folder panduan untuk bahasa yang diminta: <root>/docs/<lang>/ bila ada (folder biasa, bukan symlink)
// dan berisi dokumen; selain itu folder utama (bahasa Indonesia). Mengembalikan bahasa yang benar-benar disajikan.
func docsDir(root, lang string) (string, string) {
	base := filepath.Join(root, "docs")
	if lang == "" || lang == "id" || !docLangRE.MatchString(lang) {
		return base, "id"
	}
	d := filepath.Join(base, lang)
	if fi, err := os.Lstat(d); err != nil || !fi.IsDir() {
		return base, "id"
	}
	if m, _ := filepath.Glob(filepath.Join(d, "*.md")); len(m) == 0 {
		return base, "id"
	}
	return d, lang
}

func listDocs(dir string) []DocItem {
	out := []DocItem{}
	files, _ := filepath.Glob(filepath.Join(dir, "*.md"))
	sort.Strings(files)
	for _, f := range files {
		base := filepath.Base(f)
		if !docNameRE.MatchString(base) || len(out) >= DocMaxFiles {
			continue
		}
		fi, err := os.Lstat(f)
		if err != nil || !fi.Mode().IsRegular() || fi.Size() > DocMaxBytes {
			continue
		}
		b, err := os.ReadFile(f)
		if err != nil {
			continue
		}
		name := strings.TrimSuffix(base, ".md")
		title := name
		for _, ln := range strings.Split(string(b), "\n") {
			if t := strings.TrimSpace(ln); strings.HasPrefix(t, "# ") {
				title = strings.TrimSpace(t[2:])
				break
			}
		}
		out = append(out, DocItem{Name: name, Title: title, Content: string(b)})
	}
	return out
}

// Docs: GET /api/docs?lang=en. Bahasa yang disajikan ikut dikembalikan ("lang") agar UI bisa memberi tahu bila jatuh ke Indonesia.
func Docs(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	w.Header().Set("Cache-Control", "no-store")
	dir, served := docsDir(a.Root, r.URL.Query().Get("lang"))
	core.WriteJSON(w, 200, map[string]any{"docs": listDocs(dir), "lang": served})
}
