package sites

import (
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// envSamples: the example files that projects ship, the first one that exists counts. Same as SAMPLES in cli/labcli/laravelsetup.py.
var envSamples = []string{".env.example", ".env.dist", ".env.sample"}

// envKeyRE accepts only names the way they are written by convention. A line of a key that was pasted without quotes ("MIIEv...=") must not pass as a name.
var envKeyRE = regexp.MustCompile(`^\s*(?:export\s+)?([A-Z][A-Z0-9_]{1,80})\s*=(.*)$`)

// EnvKeys: GET /api/sites/{name}/env/keys. Names only, never a value.
type EnvKeys struct {
	Sample  string   `json:"sample"`  // "" = the project has no example file
	Exists  bool     `json:"exists"`  // .env is there
	Missing []string `json:"missing"` // in the example, not in .env
	Empty   []string `json:"empty"`   // filled in the example, empty in .env
	Extra   []string `json:"extra"`   // in .env, not in the example
	Twice   []string `json:"twice"`   // more than once in .env: only the last one counts
}

// envNames: the names in an .env file in order, whether each has a value, and the ones that occur twice. Lines inside a value in quotes are skipped.
func envNames(text string) (order []string, filled map[string]bool, twice []string) {
	filled, seen := map[string]bool{}, map[string]int{}
	quote := ""
	for _, ln := range strings.Split(text, "\n") {
		if quote != "" {
			if strings.Contains(strings.ReplaceAll(ln, `\`+quote, ""), quote) {
				quote = ""
			}
			continue
		}
		m := envKeyRE.FindStringSubmatch(strings.TrimRight(ln, "\r"))
		if m == nil || strings.HasPrefix(m[2], "=") {
			continue
		}
		v := strings.TrimSpace(m[2])
		if v != "" && (v[0] == '"' || v[0] == '\'') {
			q := v[:1]
			if rest := strings.ReplaceAll(v[1:], `\`+q, ""); !strings.Contains(rest, q) {
				quote = q
			} else if strings.HasPrefix(rest, q) {
				v = ""
			}
		} else if strings.HasPrefix(v, "#") {
			v = ""
		}
		if seen[m[1]]++; seen[m[1]] == 1 {
			order = append(order, m[1])
		} else if seen[m[1]] == 2 {
			twice = append(twice, m[1])
		}
		filled[m[1]] = v != "" || quote != ""
	}
	return order, filled, twice
}

// readSmall reads a normal file of at most MaxEnv; a link is refused, so that no other file of this Mac can be looked into.
func readSmall(p string) (string, bool) {
	fi, err := os.Lstat(p)
	if err != nil || !fi.Mode().IsRegular() || fi.Size() > MaxEnv {
		return "", false
	}
	b, err := os.ReadFile(p)
	return string(b), err == nil
}

// EnvCompare says which settings the project expects and .env does not have.
func EnvCompare(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteRead(w, r, false)
	if !ok {
		return
	}
	if ss.Role == "viewer" {
		core.WriteError(w, 403, "akun hanya-baca tidak bisa membuka ini. Minta admin, atau orang yang perannya boleh mengurusnya")
		return
	}
	p, err := envPath(a, name)
	if err != nil {
		core.WriteError(w, 400, err.Error())
		return
	}
	out := EnvKeys{Missing: []string{}, Empty: []string{}, Extra: []string{}, Twice: []string{}}
	want, sample := "", ""
	for _, s := range envSamples {
		if want, ok = readSmall(filepath.Join(filepath.Dir(p), s)); ok {
			sample = s
			break
		}
	}
	have, exists := readSmall(p)
	out.Sample, out.Exists = sample, exists
	if sample == "" {
		core.WriteJSON(w, 200, out)
		return
	}
	keys, wanted, _ := envNames(want)
	mine, filled, twice := envNames(have)
	for _, k := range keys {
		if v, in := filled[k]; !in {
			out.Missing = append(out.Missing, k)
		} else if wanted[k] && !v {
			out.Empty = append(out.Empty, k)
		}
	}
	for _, k := range mine {
		if _, in := wanted[k]; !in {
			out.Extra = append(out.Extra, k)
		}
	}
	out.Twice = append(out.Twice, twice...)
	core.WriteJSON(w, 200, out)
}
