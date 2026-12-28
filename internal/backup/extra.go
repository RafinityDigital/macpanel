package backup

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Folders: GET /api/backups/folders. The folders in the home folder that go into every backup besides MacPanel and Developer.
func Folders(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"backup", "folders", "list"}, 60*time.Second, "gagal membaca folder tambahan")
}

// homePathOK: a path below the home folder, the way the picker sends it. Never one that starts at the root of the disk.
func homePathOK(p string) bool { return bkPathOK(p) && !strings.HasPrefix(p, "/") }

// FoldersBrowse: GET /api/backups/folders/browse?path=. The folders at one level, for the picker. Admins only: it shows names from the home folder.
func FoldersBrowse(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	path := r.URL.Query().Get("path")
	if !core.AdminOnly(w, ss) {
		return
	}
	if path != "" && !homePathOK(path) {
		core.WriteError(w, 400, "nama folder tidak valid")
		return
	}
	args := []string{"backup", "folders", "browse"}
	if path != "" {
		args = append(args, path)
	}
	var out map[string]any
	if why, ok := a.LabData(args, 40*time.Second, &out); !ok { // names are shown as they are: the next request needs the exact path
		core.WriteError(w, 502, labSays(why, "gagal membaca folder tambahan"))
		return
	}
	core.WriteJSON(w, 200, out)
}

// labSays: the reason that lab gave, or the fallback when there is none that can be shown.
func labSays(out, fallback string) string {
	msg := strings.TrimSpace(strings.TrimPrefix(core.Scrub(out), "lab:"))
	if msg == "" || len(msg) > 300 {
		return fallback
	}
	return msg
}

// FoldersSet: POST /api/backups/folders {path, action: add | remove}. lab decides whether the folder may be added.
func FoldersSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Path, Action string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !homePathOK(in.Path) {
		core.WriteError(w, 400, "nama folder tidak valid")
		return
	}
	action := map[string]string{"add": "backup_folder_add", "remove": "backup_folder_remove"}[in.Action]
	if action == "" {
		core.WriteError(w, 400, "aksi folder: add atau remove")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	res := a.Mutate([]string{"backup", "folders", in.Action, in.Path}, "")
	if in.Action == "add" {
		a.Record(w, ss, a.ClientIP(r), "backup_folder_add", in.Path, res)
	} else {
		a.Record(w, ss, a.ClientIP(r), "backup_folder_remove", in.Path, res)
	}
}

// Drill: GET /api/restore/drill. The last restore test and how often it runs.
func Drill(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"restore", "drill", "--json"}, 30*time.Second, "gagal membaca hasil uji pulih")
}

// DrillRun: POST /api/restore/drill {name}. Restores a backup into a temporary place and throws it away; "" = the newest one that can be read.
func DrillRun(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Name, Lang string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	args := []string{"restore", "drill", "--lang", rsLang(in.Lang)}
	if in.Name != "" {
		if !bkNameRE.MatchString(in.Name) {
			core.WriteError(w, 400, "nama backup tidak valid")
			return
		}
		args = append(args, in.Name)
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsyncLimit(ss, a.ClientIP(r), "restore_drill", in.Name, args, "", copyLimit))
}

// DrillEvery: POST /api/restore/drill/every {days}. 0 turns the automatic test off.
func DrillEvery(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Days *int }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Days == nil || *in.Days < 0 || *in.Days > 90 {
		core.WriteError(w, 400, "jarak uji 0-90 hari (0 = mati)")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	n := strconv.Itoa(*in.Days)
	a.Record(w, ss, a.ClientIP(r), "restore_drill_every", n, a.Mutate([]string{"restore", "drill", "--every", n}, ""))
}

// DrillState: ok | bad = how the last restore test ended, "" = there was none yet.
func DrillState(a *core.App) string {
	var st struct{ Last *struct{ OK bool } }
	b, err := os.ReadFile(filepath.Join(a.Home, ".config/macminiops/restore-drill.json"))
	if err != nil || json.Unmarshal(b, &st) != nil || st.Last == nil {
		return ""
	}
	if st.Last.OK {
		return "ok"
	}
	return "bad"
}

// DrillFailed: the backup whose last restore test failed and the parts that did not come back, or "" when the last test was fine or there is none.
func DrillFailed(a *core.App) (string, []string) {
	var st struct {
		Last *struct {
			Backup string
			OK     bool
			Parts  []struct {
				ID string
				OK bool
			}
		}
	}
	b, err := os.ReadFile(filepath.Join(a.Home, ".config/macminiops/restore-drill.json"))
	if err != nil || json.Unmarshal(b, &st) != nil || st.Last == nil || st.Last.OK || !bkNameRE.MatchString(st.Last.Backup) {
		return "", nil
	}
	bad := []string{}
	for _, p := range st.Last.Parts {
		if name := drillParts[p.ID]; !p.OK && name != "" && !slices.Contains(bad, name) {
			bad = append(bad, name)
		}
	}
	return st.Last.Backup, bad
}

// drillParts: the parts by the names of their files or products, which read the same in both languages.
var drillParts = map[string]string{
	"files": "SHA256SUMS", "sites": "wwwroot", "pgsql": "PostgreSQL", "mysql": "MySQL", "mariadb": "MariaDB", "folders": "folders.tar.gz", "config": "config.tar.gz", "panel": "panel.db",
}
