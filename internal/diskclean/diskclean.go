// Package diskclean: disk analysis, cleanup based on a catalog, and a memory summary. All work goes through `macpanel clean` and `macpanel mem`. The panel never sends
// paths: only ids of catalog entries, whose format is validated here and which the CLI checks again.
package diskclean

import (
	"encoding/json"
	"net/http"
	"regexp"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

const maxIDs = 80

// Format of a catalog id: "go-build" or "bk:folder-name". Without a slash or a leading "-", so it always names something inside its own folder.
var idRE = regexp.MustCompile(`^(?:bk:|cx:|lc:|xc:)?[A-Za-z0-9][A-Za-z0-9._-]{0,89}$`)

func validIDs(ids []string) (string, bool) {
	if len(ids) < 1 || len(ids) > maxIDs {
		return "pilih 1 sampai 80 entri", false
	}
	seen := map[string]bool{}
	for _, id := range ids {
		if !idRE.MatchString(id) || strings.Contains(id, "..") {
			return "id entri tidak valid", false
		}
		if seen[id] {
			return "id entri ganda", false
		}
		seen[id] = true
	}
	return "", true
}

// carefulStatic: fixed catalog ids (not bk:/cx: folders) of the Careful tier in cli/labcli/clean.py. A test (TestCarefulStaticMatchesCatalog) keeps this list
// from drifting away from the catalog.
var carefulStatic = map[string]bool{"docker-build-all": true, "colima-cache": true}

func careful(ids []string) []string {
	var out []string
	for _, id := range ids {
		if strings.HasPrefix(id, "bk:") || strings.HasPrefix(id, "cx:") || carefulStatic[id] {
			out = append(out, id)
		}
	}
	return out
}

// detected: ids of app caches that were detected automatically ("lc:name" in ~/Library/Caches, "xc:name" in ~/.cache). The CLI computes their class ("aman",
// "tinjau" or "terkunci") again; only the format of the id and the explicit consent are guarded here.
func detected(ids []string) bool {
	for _, id := range ids {
		if strings.HasPrefix(id, "lc:") || strings.HasPrefix(id, "xc:") {
			return true
		}
	}
	return false
}

func pass(w http.ResponseWriter, res core.Result, fail string) (json.RawMessage, bool) {
	if res.Code != 0 {
		core.WriteError(w, 502, fail)
		return nil, false
	}
	out := strings.TrimSpace(res.Out)
	if !json.Valid([]byte(out)) {
		core.WriteError(w, 502, fail)
		return nil, false
	}
	return json.RawMessage(out), true
}

// Last: GET /api/clean. The result of the last analysis (null when there has never been one).
func Last(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	raw, ok := pass(w, a.RunLab([]string{"clean", "last"}, ""), "tidak bisa membaca hasil analisis")
	if !ok {
		return
	}
	core.WriteJSON(w, 200, map[string]any{"scan": raw})
}

// Scan: POST /api/clean/scan. The measurement is heavy (tens of seconds), so it runs as a job.
func Scan(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "clean_scan", "disk", []string{"clean", "scan"}, ""))
}

type runIn struct {
	IDs       []string `json:"ids"`
	Typed     string   `json:"typed"`
	ReviewAck bool     `json:"review_ack"`
}

// Preview: POST /api/clean/preview. A preview (dry run) that deletes nothing.
func Preview(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in runIn
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if msg, ok := validIDs(in.IDs); !ok {
		core.WriteError(w, 400, msg)
		return
	}
	args := append([]string{"clean", "run"}, in.IDs...)
	raw, ok := pass(w, a.RunLabTimeout(args, "", a.LongTimeout), "pratinjau gagal")
	if !ok {
		return
	}
	core.WriteJSON(w, 200, map[string]any{"preview": raw})
}

// Run: POST /api/clean/run. Deletes; step-up is required. Careful tier: exactly one folder per request, and the folder name has to be typed again (`typed`).
func Run(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in runIn
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if msg, ok := validIDs(in.IDs); !ok {
		core.WriteError(w, 400, msg)
		return
	}
	args := append([]string{"clean", "run"}, in.IDs...)
	if c := careful(in.IDs); len(c) > 0 {
		if len(in.IDs) != 1 {
			core.WriteError(w, 400, "folder tingkat Hati-hati dihapus satu per satu, tanpa digabung")
			return
		}
		if in.Typed != strings.TrimPrefix(strings.TrimPrefix(c[0], "bk:"), "cx:") {
			core.WriteError(w, 400, "ketik ulang nama folder persis untuk melanjutkan")
			return
		}
		args = append(args, "--confirm-careful")
	}
	if detected(in.IDs) {
		if len(careful(in.IDs)) > 0 {
			core.WriteError(w, 400, "folder Hati-hati tidak digabung dengan cache terdeteksi")
			return
		}
		if !in.ReviewAck {
			core.WriteError(w, 400, "centang persetujuan: isi cache terdeteksi tidak bisa dibuktikan aman")
			return
		}
		args = append(args, "--confirm-review")
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args = append(args, "--apply")
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "clean_run", strings.Join(in.IDs, ","), args, ""))
}

// Mem: GET /api/mem. A memory summary, the biggest processes per service, and suggestions for saving memory.
func Mem(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	raw, ok := pass(w, a.RunLab([]string{"mem", "top"}, ""), "tidak bisa membaca memori")
	if !ok {
		return
	}
	core.WriteJSON(w, 200, raw)
}

// History: GET /api/clean/history. The history of real cleanups (newest first) and the total space freed so far.
func History(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	raw, ok := pass(w, a.RunLab([]string{"clean", "history"}, ""), "tidak bisa membaca riwayat pembersihan")
	if !ok {
		return
	}
	core.WriteJSON(w, 200, raw)
}

// Whitelist: GET /api/clean/whitelist. The ids of the entries that are protected from cleanup.
func Whitelist(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	raw, ok := pass(w, a.RunLab([]string{"clean", "whitelist", "list"}, ""), "tidak bisa membaca daftar perlindungan")
	if !ok {
		return
	}
	core.WriteJSON(w, 200, raw)
}

// Protect: POST /api/clean/whitelist. Adding protection does not need step-up (it only adds safety); removing it does.
func Protect(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		ID      string `json:"id"`
		Protect bool   `json:"protect"`
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if msg, ok := validIDs([]string{in.ID}); !ok {
		core.WriteError(w, 400, msg)
		return
	}
	if in.Protect {
		a.Record(w, ss, a.ClientIP(r), "clean_protect", in.ID, a.Mutate([]string{"clean", "whitelist", "add", in.ID}, ""))
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "clean_unprotect", in.ID, a.Mutate([]string{"clean", "whitelist", "remove", in.ID}, ""))
}

// installerIDRE: installer id = "in:" + 12 hex digits of the hash of the relative path (made by the CLI). The client never sends a path.
var installerIDRE = regexp.MustCompile(`^in:[0-9a-f]{12}\z`)

// Installers: GET /api/clean/installers. The list of old installers in Downloads/Desktop. Read-only.
func Installers(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	raw, ok := pass(w, a.RunLab([]string{"clean", "installers", "scan"}, ""), "tidak bisa membaca daftar installer")
	if !ok {
		return
	}
	core.WriteJSON(w, 200, raw)
}

// InstallersTrash: POST /api/clean/installers/trash. Moves them to the Trash (not a permanent deletion); the CLI scans again and only acts on ids that are in
// the fresh result. Runs as a job; needs step-up.
func InstallersTrash(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		IDs []string `json:"ids"`
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if len(in.IDs) < 1 || len(in.IDs) > maxIDs {
		core.WriteError(w, 400, "pilih 1 sampai 80 installer")
		return
	}
	seen := map[string]bool{}
	for _, id := range in.IDs {
		if !installerIDRE.MatchString(id) || seen[id] {
			core.WriteError(w, 400, "id installer tidak valid atau ganda")
			return
		}
		seen[id] = true
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := append(append([]string{"clean", "installers", "trash"}, in.IDs...), "--apply")
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "clean_installers", strings.Join(in.IDs, ","), args, ""))
}

// Large: GET /api/clean/large. The result of the last search for large files (null when there has never been one). Read-only.
func Large(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	raw, ok := pass(w, a.RunLab([]string{"clean", "large", "last"}, ""), "tidak bisa membaca daftar berkas besar")
	if !ok {
		return
	}
	core.WriteJSON(w, 200, map[string]any{"large": raw})
}

// LargeScan: POST /api/clean/large/scan. Walks through the home folder (up to 60 seconds), so it runs as a job. Changes nothing.
func LargeScan(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "clean_large", "disk", []string{"clean", "large", "scan"}, ""))
}

// purgeIDRE: dependency removal id = "pg:" + 12 hex digits of the hash of the relative path (made by the CLI). The client never sends a path.
var purgeIDRE = regexp.MustCompile(`^pg:[0-9a-f]{12}\z`)

// Purge: GET /api/clean/purge. The result of the last search for node_modules/vendor (null when there has never been one). Read-only.
func Purge(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	raw, ok := pass(w, a.RunLab([]string{"clean", "purge", "last"}, ""), "tidak bisa membaca daftar node_modules/vendor")
	if !ok {
		return
	}
	core.WriteJSON(w, 200, map[string]any{"purge": raw})
}

// PurgeScan: POST /api/clean/purge/scan. Walks through the home folder (up to 60 seconds), so it runs as a job. Changes nothing.
func PurgeScan(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "clean_purge_scan", "disk", []string{"clean", "purge", "scan"}, ""))
}

// PurgeRun: POST /api/clean/purge/run. Deletes node_modules/vendor (permanently; they can be installed again from the lockfile). The CLI scans again and only
// acts on ids that are eligible in the fresh result (not served by nginx, not used by a process, inactive, with a lockfile). Job; step-up.
func PurgeRun(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		IDs []string `json:"ids"`
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if len(in.IDs) < 1 || len(in.IDs) > maxIDs {
		core.WriteError(w, 400, "pilih 1 sampai 80 folder")
		return
	}
	seen := map[string]bool{}
	for _, id := range in.IDs {
		if !purgeIDRE.MatchString(id) || seen[id] {
			core.WriteError(w, 400, "id folder tidak valid atau ganda")
			return
		}
		seen[id] = true
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := append(append([]string{"clean", "purge", "run"}, in.IDs...), "--apply")
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "clean_purge", strings.Join(in.IDs, ","), args, ""))
}

var (
	agentIDRE = regexp.MustCompile(`^la:[0-9a-f]{12}\z`)
	optIDs    = map[string]bool{"op:saved-state": true, "op:ql-cache": true}
)

// Optimize: GET /api/clean/optimize. LaunchAgent schedules with a problem, and the maintenance tasks with their estimated effect. Read-only.
func Optimize(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	ag, ok := pass(w, a.RunLab([]string{"clean", "agents", "scan"}, ""), "tidak bisa membaca daftar LaunchAgent")
	if !ok {
		return
	}
	op, ok := pass(w, a.RunLab([]string{"clean", "optimize", "scan"}, ""), "tidak bisa membaca tugas pemeliharaan")
	if !ok {
		return
	}
	core.WriteJSON(w, 200, map[string]any{"agents": ag, "optimize": op})
}

// AgentsAct: POST /api/clean/agents/act. {action: disable|trash, ids}. Only orphaned schedules are processed (the CLI scans again). Job; step-up.
func AgentsAct(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Action string   `json:"action"`
		IDs    []string `json:"ids"`
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if in.Action != "disable" && in.Action != "trash" {
		core.WriteError(w, 400, "aksi harus disable atau trash")
		return
	}
	if len(in.IDs) < 1 || len(in.IDs) > maxIDs {
		core.WriteError(w, 400, "pilih 1 sampai 80 jadwal")
		return
	}
	seen := map[string]bool{}
	for _, id := range in.IDs {
		if !agentIDRE.MatchString(id) || seen[id] {
			core.WriteError(w, 400, "id jadwal tidak valid atau ganda")
			return
		}
		seen[id] = true
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := append(append([]string{"clean", "agents", in.Action}, in.IDs...), "--apply")
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "clean_agents", in.Action+":"+strings.Join(in.IDs, ","), args, ""))
}

// OptimizeRun: POST /api/clean/optimize/run. {ids} from a fixed list. Job; step-up.
func OptimizeRun(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		IDs []string `json:"ids"`
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if len(in.IDs) < 1 || len(in.IDs) > len(optIDs) {
		core.WriteError(w, 400, "pilih 1 sampai 2 tugas")
		return
	}
	seen := map[string]bool{}
	for _, id := range in.IDs {
		if !optIDs[id] || seen[id] {
			core.WriteError(w, 400, "tugas tidak dikenal atau ganda")
			return
		}
		seen[id] = true
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := append(append([]string{"clean", "optimize", "run"}, in.IDs...), "--apply")
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "clean_optimize", strings.Join(in.IDs, ","), args, ""))
}

// appIDRE: app id = "ap:" + 12 hex digits of the hash of the path (made by the CLI). The client never sends a path.
var appIDRE = regexp.MustCompile(`^ap:[0-9a-f]{12}\z`)

const maxAppIDs = 10

// Apps: GET /api/clean/apps. The result of the last search for apps (null when there has never been one). Read-only.
func Apps(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	raw, ok := pass(w, a.RunLab([]string{"clean", "apps", "last"}, ""), "tidak bisa membaca daftar aplikasi")
	if !ok {
		return
	}
	core.WriteJSON(w, 200, map[string]any{"apps": raw})
}

// AppsScan: POST /api/clean/apps/scan. Measures all apps (tens of seconds), so it runs as a job. Changes nothing.
func AppsScan(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "clean_apps_scan", "disk", []string{"clean", "apps", "scan"}, ""))
}

// AppsRemove: POST /api/clean/apps/remove. Moves apps to the Trash (not a permanent deletion), without sudo. The CLI scans again and only acts on eligible ids
// (owned by the user, not protected, not running). Job; step-up.
func AppsRemove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		IDs []string `json:"ids"`
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if len(in.IDs) < 1 || len(in.IDs) > maxAppIDs {
		core.WriteError(w, 400, "pilih 1 sampai 10 aplikasi")
		return
	}
	seen := map[string]bool{}
	for _, id := range in.IDs {
		if !appIDRE.MatchString(id) || seen[id] {
			core.WriteError(w, 400, "id aplikasi tidak valid atau ganda")
			return
		}
		seen[id] = true
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := append(append([]string{"clean", "apps", "remove"}, in.IDs...), "--apply")
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "clean_apps", strings.Join(in.IDs, ","), args, ""))
}
