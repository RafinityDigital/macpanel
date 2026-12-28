package updates

import (
	"context"
	"encoding/json"
	"fmt"
	"math"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"slices"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// The second and third tab of the Updates page: known holes in the packages of projects (cli/labcli/pkgaudit.py), and until when the installed versions of PHP,
// Node, the databases and Laravel get fixes (cli/labcli/support.py).

// PkgTo: the version to go to. Above = anything newer than it.
type PkgTo struct {
	Version string `json:"version"`
	Above   bool   `json:"above"`
}

// PkgFix: All closes every hole, Near stays within the same major version and closes Closes of them.
type PkgFix struct {
	All    *PkgTo `json:"all"`
	Near   *PkgTo `json:"near"`
	Closes int    `json:"closes"`
}

// PkgHole: one published hole.
type PkgHole struct {
	Severity string `json:"severity"`
	Title    string `json:"title"`
	CVE      string `json:"cve"`
	Link     string `json:"link"`
}

// PkgRow: one package with holes.
type PkgRow struct {
	Name     string    `json:"name"`
	Version  string    `json:"version"`
	Dev      bool      `json:"dev"` // only used while developing, so it does not go to the server
	Severity string    `json:"severity"`
	N        int       `json:"n"`
	To       PkgFix    `json:"to"`
	Fix      string    `json:"fix"` // version | yes | major | none
	Holes    []PkgHole `json:"holes"`
}

// PkgCheck: the result of one package manager. At = when it last worked; Error = why the last try did not.
type PkgCheck struct {
	Tool  string   `json:"tool"`
	At    int64    `json:"at"`
	Rows  []PkgRow `json:"rows"`
	Error string   `json:"error"`
	// Private: packages that were not checked, because their names are not sent out.
	Private int `json:"private"`
}

// PkgProject: a folder with a lock file.
type PkgProject struct {
	Path   string     `json:"path"`
	Checks []PkgCheck `json:"checks"`
	Muted  bool       `json:"muted"`
}

// PkgAudit: the answer of GET /api/pkgs/audit.
type PkgAudit struct {
	At       int64        `json:"at"`
	Auto     bool         `json:"auto"`
	Projects []PkgProject `json:"projects"`
	Roots    []string     `json:"roots"`
}

const (
	pkgEvery  = 7 * 24 * time.Hour
	pkgRetry  = 6 * time.Hour // a check that found no internet
	careFirst = 6 * time.Minute
	careTick  = time.Hour
	careLimit = 10 * time.Minute
	// SupportSoon: this long before the end of support an alert appears.
	SupportSoon = 30
)

var pkgPathRE = regexp.MustCompile(`^~?/[^\x00-\x1f\x7f]{1,400}$`)

// Audit: GET /api/pkgs/audit; ?fresh=1 asks Packagist and the npm registry again.
func Audit(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	args := []string{"audit", "list"}
	if r.URL.Query().Get("fresh") == "1" {
		if ss.Role == "viewer" {
			core.WriteError(w, 403, "hanya admin")
			return
		}
		args = []string{"audit", "scan", "--json"}
	}
	out := PkgAudit{}
	if _, ok := a.LabData(args, 140*time.Second, &out); !ok { // shorter than the write timeout of the server
		core.WriteError(w, 502, "gagal memeriksa celah paket")
		return
	}
	if out.Projects == nil {
		out.Projects = []PkgProject{}
	}
	if out.Roots == nil {
		out.Roots = []string{}
	}
	for i := range out.Projects {
		p := &out.Projects[i]
		if p.Checks == nil {
			p.Checks = []PkgCheck{}
		}
		for j := range p.Checks {
			if p.Checks[j].Rows == nil {
				p.Checks[j].Rows = []PkgRow{}
			}
		}
	}
	core.WriteJSON(w, 200, out)
}

// AuditMute: POST /api/pkgs/audit/mute {path, on}. A project that is left as it is on purpose is not mentioned anymore.
func AuditMute(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Path string
		On   bool
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if !pkgPathRE.MatchString(in.Path) {
		core.WriteError(w, 400, "nama folder tidak valid")
		return
	}
	if in.On {
		a.Record(w, ss, a.ClientIP(r), "pkgs_mute", in.Path, a.Mutate([]string{"audit", "mute", in.Path}, ""))
	} else {
		a.Record(w, ss, a.ClientIP(r), "pkgs_unmute", in.Path, a.Mutate([]string{"audit", "unmute", in.Path}, ""))
	}
}

// AuditAuto: POST /api/pkgs/audit/auto {on}. The weekly check; it sends the names and versions of packages out.
func AuditAuto(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ On *bool }
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if in.On == nil {
		core.WriteError(w, 400, "on wajib diisi (true atau false)")
		return
	}
	if *in.On {
		a.Record(w, ss, a.ClientIP(r), "pkgs_auto_on", "", a.Mutate([]string{"audit", "auto", "on"}, ""))
	} else {
		a.Record(w, ss, a.ClientIP(r), "pkgs_auto_off", "", a.Mutate([]string{"audit", "auto", "off"}, ""))
	}
}

func readCare(a *core.App, name string, v any) bool {
	b, err := os.ReadFile(filepath.Join(a.Home, ".config/macminiops", name))
	return err == nil && json.Unmarshal(b, v) == nil
}

type auditState struct {
	At       int64
	Auto     *bool
	Again    bool // a project could not be checked for a reason that passes, such as no internet
	Projects []PkgProject
	Muted    []string
}

// CriticalPkgs: the projects with a critical hole in a package that goes to the server, and how many such packages there are. From the stored result.
func CriticalPkgs(a *core.App) (names []string, n int) {
	var st auditState
	if !readCare(a, "pkg-audit.json", &st) {
		return nil, 0
	}
	for _, p := range st.Projects {
		if slices.Contains(st.Muted, p.Path) {
			continue
		}
		bad := 0
		for _, c := range p.Checks {
			for _, r := range c.Rows {
				if r.Severity == "critical" && !r.Dev {
					bad++
				}
			}
		}
		if bad == 0 {
			continue
		}
		name := path.Base(p.Path)
		if name == "app" { // ~/MacPanel/wwwroot/toko/app says more by the name above it
			name = path.Base(path.Dir(p.Path))
		}
		names, n = append(names, name), n+bad
	}
	return names, n
}

// auditDue: the weekly check, or another try soon after one that did not get an answer for every project.
func auditDue(st auditState, now time.Time) bool {
	if st.Auto != nil && !*st.Auto {
		return false
	}
	age := now.Sub(time.Unix(st.At, 0))
	if st.At == 0 || age >= pkgEvery {
		return true
	}
	if !st.Again {
		return false
	}
	oldest := int64(math.MaxInt64)
	for _, p := range st.Projects {
		for _, c := range p.Checks {
			if c.Error != "" {
				oldest = min(oldest, c.At)
			}
		}
	}
	return oldest != math.MaxInt64 && age >= pkgRetry && now.Sub(time.Unix(oldest, 0)) >= pkgEvery
}

// SupportRow: one installed version.
type SupportRow struct {
	Kind    string   `json:"kind"`
	Name    string   `json:"name"`
	Version string   `json:"version"`
	Cycle   string   `json:"cycle"`
	EOL     string   `json:"eol"`     // the last day with security fixes; "" = no date yet
	Support string   `json:"support"` // the last day with all fixes
	State   string   `json:"state"`   // ended | soon | security | ok
	Days    *int     `json:"days"`
	Used    []string `json:"used"`
}

type supportList struct {
	Made string       `json:"made"` // date of the table
	Rows []SupportRow `json:"rows"`
}

// Support: GET /api/support.
func Support(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	l := supportList{}
	if _, ok := a.LabData([]string{"support", "list"}, 40*time.Second, &l); !ok {
		core.WriteError(w, 502, "gagal membaca masa dukungan")
		return
	}
	if l.Rows == nil {
		l.Rows = []SupportRow{}
	}
	for i := range l.Rows {
		if l.Rows[i].Used == nil {
			l.Rows[i].Used = []string{}
		}
	}
	core.WriteJSON(w, 200, l)
}

// SupportEnding: versions in use that get no more security fixes, and those for which that is less than SupportSoon days away, with the days until the first of
// them. Laravel is left out: that is a decision about a project, not about this Mac, and the page shows it.
func SupportEnding(a *core.App) (ended, soon []string, days int) {
	var l supportList
	if !readCare(a, "support.json", &l) {
		return nil, nil, 0
	}
	days = SupportSoon
	for _, r := range l.Rows {
		end, err := time.Parse("2006-01-02", r.EOL)
		if err != nil || len(r.Used) == 0 || r.Kind == "laravel" {
			continue
		}
		left := int(math.Floor(end.Add(24*time.Hour).Sub(a.Now()).Hours() / 24)) // the last day itself still counts
		name := fmt.Sprintf("%s %s", r.Name, r.Cycle)
		switch {
		case left < 0:
			ended = append(ended, name)
		case left <= SupportSoon:
			soon, days = append(soon, name), min(days, left)
		}
	}
	return ended, soon, days
}

// CareTick does what is due.
func CareTick(a *core.App, now time.Time) {
	a.RunLabTimeout([]string{"support", "list"}, "", time.Minute)
	var st auditState
	readCare(a, "pkg-audit.json", &st)
	if auditDue(st, now) {
		a.RunLabTimeout([]string{"audit", "scan"}, "", careLimit)
	}
}

// RunCare looks once an hour whether something is due, so that a Mac that was off in between catches up.
func RunCare(ctx context.Context, a *core.App) {
	wait := careFirst
	for {
		select {
		case <-ctx.Done():
			return
		case <-time.After(wait):
		}
		wait = careTick
		CareTick(a, a.Now())
	}
}
