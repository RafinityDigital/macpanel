package backup

import (
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

func BackupPrunePreview(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	q := r.URL.Query()
	keep, hasKeep, ok := core.IntParam(w, q.Get("keep"), 1, 60)
	if !ok {
		return
	}
	days, hasDays, ok := core.IntParam(w, q.Get("days"), 0, 3650)
	if !ok {
		return
	}
	args := []string{"backup", "prune", "--dry-run"}
	if hasKeep {
		args = append(args, "--keep", strconv.Itoa(keep))
	}
	if hasDays {
		args = append(args, "--days", strconv.Itoa(days))
	}
	core.LabJSON(a, w, args, 30e9, "gagal menghitung rencana pembersihan")
}

func BackupPrune(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	// Names and Loc come from the preview: with them nothing is deleted when the plan has changed since.
	var in struct {
		Keep, Days int
		Names      []string
		Loc        string
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Keep < 1 || in.Keep > 60 || in.Days < 0 || in.Days > 3650 {
		core.WriteError(w, 400, "simpan 1-60 backup, umur 0-3650 hari")
		return
	}
	if len(in.Names) > bkPlanMax || !validCopies(in.Names, nil) || in.Loc != "" && !bkLocOK(in.Loc) {
		core.WriteError(w, 400, "parameter tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"backup", "prune", "--keep", strconv.Itoa(in.Keep), "--days", strconv.Itoa(in.Days)}
	if in.Names != nil {
		args = append(append(args, "--expect"), in.Names...)
		if in.Loc != "" {
			args = append(args, "--loc", in.Loc)
		}
	}
	a.Record(w, ss, a.ClientIP(r), "backup_prune", "keep "+strconv.Itoa(in.Keep)+" days "+strconv.Itoa(in.Days), a.Mutate(args, ""))
}

// bkPlanMax: more backups than one location ever lists.
const bkPlanMax = 200

// validCopies: every name has the form of a backup, and nothing is named twice. The same backup may be on two disks, so locs says which copy is meant, one for
// each name; without locs `lab` refuses a name that exists twice.
func validCopies(names, locs []string) bool {
	if len(locs) != 0 && len(locs) != len(names) {
		return false
	}
	seen := map[string]bool{}
	for i, n := range names {
		id := n
		if len(locs) != 0 {
			if !bkLocOK(locs[i]) {
				return false
			}
			id = locs[i] + "|" + n
		}
		if !bkNameRE.MatchString(n) || seen[id] {
			return false
		}
		seen[id] = true
	}
	return true
}

func BackupDelete(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Names, Locs []string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if len(in.Names) < 1 || len(in.Names) > 30 {
		core.WriteError(w, 400, "pilih 1-30 backup")
		return
	}
	if !validCopies(in.Names, in.Locs) {
		core.WriteError(w, 400, "nama backup tidak valid atau ganda")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := append([]string{"backup", "delete"}, in.Names...)
	if len(in.Locs) > 0 {
		args = append(append(args, "--loc"), in.Locs...)
	}
	a.Record(w, ss, a.ClientIP(r), "backup_delete", strconv.Itoa(len(in.Names))+" backup", a.Mutate(args, ""))
}

func BackupExtras(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"backup", "extras", "info"}, 60e9, "gagal membaca pemakaian")
}

func extrasKind(w http.ResponseWriter, k string) bool {
	if k != "db" && k != "restore" {
		core.WriteError(w, 400, "jenis: db atau restore")
		return false
	}
	return true
}

func BackupExtrasPreview(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	q := r.URL.Query()
	if !extrasKind(w, q.Get("kind")) {
		return
	}
	days, _, ok := core.IntParam(w, q.Get("days"), 0, 3650)
	if !ok {
		return
	}
	core.LabJSON(a, w, []string{"backup", "extras", q.Get("kind"), "--days", strconv.Itoa(days), "--dry-run"}, 30e9, "gagal menghitung")
}

func BackupExtrasClean(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Kind string
		Days int
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !extrasKind(w, in.Kind) || in.Days < 0 || in.Days > 3650 {
		if in.Kind == "db" || in.Kind == "restore" {
			core.WriteError(w, 400, "umur 0-3650 hari (0 = semua)")
		}
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "backup_extras_clean", in.Kind+" days "+strconv.Itoa(in.Days), a.Mutate([]string{"backup", "extras", in.Kind, "--days", strconv.Itoa(in.Days)}, ""))
}

type BackupRow struct {
	Name  string   `json:"name"`
	At    int64    `json:"at"`
	Size  int64    `json:"size"`
	Files []string `json:"files"`
	// Loc: the backup location ("internal" or /Volumes/<disk>[/sub]); Available false = its disk is not mounted at the moment (the row is still shown).
	Loc       string `json:"loc"`
	Available bool   `json:"available"`
	// Path: the folder of this backup, as a full path (~/... on the internal disk, /Volumes/<disk>/... on an external one).
	Path string `json:"path"`
	// Skipped: database engines (pgsql, mysql, mariadb) that are not in this backup. Absent = the backup is complete.
	Skipped []string `json:"skipped,omitempty"`
	// Purpose: "update" for a backup that was made for an update, which has a retention of its own. Absent = an ordinary one, scheduled or by hand.
	Purpose string `json:"purpose,omitempty"`
}

func Backups(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	res := a.RunLab([]string{"backup", "list"}, "")
	var l struct {
		Backups []BackupRow `json:"backups"`
		// Locations/Active: the locations (internal + readable disks + those used before) and the active one, passed on from `macpanel backup list`.
		Locations []map[string]any `json:"locations"`
		Active    string           `json:"active"`
		Offsite   bool             `json:"offsite"`
		// OffsiteInfo is passed on unchanged from `macpanel backup list` (configured, ok, error, ...).
		OffsiteInfo map[string]any `json:"offsite_info,omitempty"`
	}
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &l) {
		core.WriteError(w, 502, "gagal membaca daftar backup")
		return
	}
	if l.Backups == nil {
		l.Backups = []BackupRow{}
	}
	if l.Locations == nil {
		l.Locations = []map[string]any{}
	}
	core.WriteJSON(w, 200, l)
}

// copyLimit: the time depends on the amount of data and the speed of the target disk (slow USB). With the normal limit for long actions (30 minutes) a large
// backup would always get SIGKILL halfway, so it would never succeed from the panel.
const copyLimit = 3 * time.Hour

func BackupRun(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsyncLimit(ss, a.ClientIP(r), "backup_run", "lokal", []string{"backup", "run"}, "", copyLimit))
}

var bkNameRE = regexp.MustCompile(`^[0-9]{8}-[0-9]{6}$`)

// bkLocRE: a backup location = "internal" or a folder below /Volumes/<disk> (at most 4 levels). `macpanel backup loc set` validates it again.
var bkLocRE = regexp.MustCompile(`^(internal|/Volumes/[A-Za-z0-9._@+ -]{1,80}(/[A-Za-z0-9._@+ -]{1,80}){0,3})$`)

func bkLocOK(p string) bool {
	if !bkLocRE.MatchString(p) {
		return false
	}
	for _, s := range strings.Split(p, "/") {
		if s == ".." {
			return false
		}
	}
	return true
}

const bkMoveMax = 10

var bkTimeRE = regexp.MustCompile(`^([01][0-9]|2[0-3]):[0-5][0-9]$`)

// bkPathRE: a path inside the archive. `macpanel backup extract` matches it LITERALLY (tarfile, not a glob), so parentheses, square brackets, and % (e.g. "(main)",
// "[id]") are safe. Still rejected: control characters, shell and glob metacharacters (; $ ` | < > \ " * ?). A leading "-" is rejected so that it is not read
// as an option.
var bkPathRE = regexp.MustCompile("^[^\\x00-\\x1f\\x7f;$`|<>\\\\\"*?]{1,300}$")

func bkPathOK(p string) bool {
	if !bkPathRE.MatchString(p) || strings.HasPrefix(p, "-") {
		return false
	}
	for _, s := range strings.Split(p, "/") {
		if s == ".." {
			return false
		}
	}
	return true
}

func bkPart(p string) bool { return p == "developer" || p == "folders" || p == "dotfiles" }

func BackupCfgGet(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	res := a.RunLab([]string{"backup", "config", "get"}, "")
	var c struct {
		Time      string `json:"time"`
		Keep      int    `json:"keep"`
		Days      int    `json:"days"`
		ExtraDays int    `json:"extra_days"`
		Enabled   bool   `json:"enabled"`
		EveryDays int    `json:"every_days"`
	}
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &c) {
		core.WriteError(w, 502, "gagal membaca jadwal backup")
		return
	}
	core.WriteJSON(w, 200, c)
}

func BackupCfgSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Time      string
		Keep      int
		Days      int
		ExtraDays int   `json:"extra_days"`
		Enabled   *bool `json:"enabled"`
		EveryDays int   `json:"every_days"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !bkTimeRE.MatchString(in.Time) || in.Keep < 1 || in.Keep > 60 || in.Days < 0 || in.Days > 3650 || in.ExtraDays < 0 || in.ExtraDays > 3650 || in.EveryDays < 0 || in.EveryDays > 30 {
		core.WriteError(w, 400, "jam HH:MM dan simpan 1-60 backup")
		return
	}
	enabled, every := "yes", in.EveryDays
	if in.Enabled != nil && !*in.Enabled {
		enabled = "no"
	}
	if every == 0 {
		every = 1
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "backup_config", in.Time+" keep "+strconv.Itoa(in.Keep), a.Mutate([]string{"backup", "config", "set", "--time", in.Time, "--keep", strconv.Itoa(in.Keep), "--days", strconv.Itoa(in.Days), "--extra-days", strconv.Itoa(in.ExtraDays), "--enabled", enabled, "--every-days", strconv.Itoa(every)}, ""))
}

// BackupEntry: one file/folder inside the archive. Size of a folder = the recursive total; OK false = the name contains a character that is not supported (it
// cannot be opened/extracted).
type BackupEntry struct {
	Name  string `json:"name"`
	Dir   bool   `json:"dir"`
	Size  int64  `json:"size"`
	Mtime int64  `json:"mtime"`
	OK    bool   `json:"ok"`
}

func BackupLs(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	q := r.URL.Query()
	name, part, prefix := q.Get("name"), q.Get("part"), q.Get("prefix")
	if !bkNameRE.MatchString(name) || !bkPart(part) || (prefix != "" && !bkPathOK(prefix)) {
		core.WriteError(w, 400, "parameter tidak valid")
		return
	}
	args := []string{"backup", "ls", name, part}
	if prefix != "" {
		args = append(args, prefix)
	}
	// The first read of an archive builds its index (a few seconds; longer on a slow external disk); after that it is instant.
	res := a.RunLabTimeout(args, "", 180e9)
	var l struct {
		Prefix    string         `json:"prefix"`
		Entries   []BackupEntry  `json:"entries"`
		Truncated bool           `json:"truncated"`
		Missing   bool           `json:"missing"`
		Archive   map[string]any `json:"archive"`
	}
	if res.Code != 0 && strings.Contains(res.Out, "arsip tidak ada") {
		core.WriteError(w, 404, "arsip tidak ada (disk lokasinya mungkin sedang tidak terpasang)")
		return
	}
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &l) {
		core.WriteError(w, 502, "gagal membaca isi arsip")
		return
	}
	if l.Entries == nil {
		l.Entries = []BackupEntry{}
	}
	core.WriteJSON(w, 200, l)
}

func BackupExtract(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Name, Part, Path string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	in.Path = strings.Trim(in.Path, "/")
	if !bkNameRE.MatchString(in.Name) || !bkPart(in.Part) || in.Path == "" || !bkPathOK(in.Path) {
		core.WriteError(w, 400, "parameter tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "backup_extract", in.Name+" "+in.Part+" "+in.Path, []string{"backup", "extract", in.Name, in.Part, in.Path}, ""))
}

// BackupLocations: the known backup locations (internal, the mounted disks with their format and free space, and the disks used before but now unplugged).
func BackupLocations(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	res := a.RunLab([]string{"backup", "loc", "list"}, "")
	var l struct {
		Active    string           `json:"active"`
		Locations []map[string]any `json:"locations"`
		Backups   int              `json:"backups"`
	}
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &l) {
		core.WriteError(w, 502, "gagal membaca daftar lokasi backup")
		return
	}
	if l.Locations == nil {
		l.Locations = []map[string]any{}
	}
	core.WriteJSON(w, 200, l)
}

// BackupLocationSet: chooses the single backup location. Choosing a location turns off the old offsite copy (one location).
func BackupLocationSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Loc string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !bkLocOK(in.Loc) {
		core.WriteError(w, 400, "lokasi harus internal atau folder di bawah /Volumes/<nama disk>")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "backup_location", in.Loc, a.Mutate([]string{"backup", "loc", "set", "--loc", in.Loc}, ""))
}

// BackupMove: copies the backups from the old location to the active one, verifies the checksums, and only then deletes the source (a job; it can take long).
func BackupMove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Names, Locs []string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if len(in.Names) < 1 || len(in.Names) > bkMoveMax {
		core.WriteError(w, 400, "pilih 1-10 backup")
		return
	}
	if !validCopies(in.Names, in.Locs) {
		core.WriteError(w, 400, "nama backup tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := append([]string{"backup", "loc", "move", "--names"}, in.Names...)
	if len(in.Locs) > 0 {
		args = append(append(args, "--from"), in.Locs...)
	}
	core.RespondAsync(w, a.StartAsyncLimit(ss, a.ClientIP(r), "backup_move", strings.Join(in.Names, " "), args, "", copyLimit))
}

// BackupLocationForget: forgets a location whose disk is no longer used (removes it from the catalog; the content of the disk is not touched). Only for an
// external disk that is not mounted and is not the active location; `macpanel backup loc forget` checks all of this again.
func BackupLocationForget(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Loc string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Loc == "internal" || !bkLocOK(in.Loc) {
		core.WriteError(w, 400, "lokasi harus berupa disk eksternal di bawah /Volumes/<nama disk>")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "backup_forget", in.Loc, a.Mutate([]string{"backup", "loc", "forget", "--loc", in.Loc}, ""))
}
