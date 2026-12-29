package system

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"syscall"
)

// OffsiteInfo: the state of the offsite copy (external disk). Same source of truth as `macpanel backup dest status`: the last sync record from backup.sh
// (offsite-last.json) + the destination in backup-dest.conf.
type OffsiteInfo struct {
	Configured bool   `json:"configured"`
	OK         bool   `json:"ok"`
	Error      string `json:"error,omitempty"`
}

const offsiteMaxStaleDays = 14

var (
	reEvery   = regexp.MustCompile(`(?m)^EVERY_DAYS=(\d{1,2})$`)
	reEnabled = regexp.MustCompile(`(?m)^ENABLED=([01])$`)
	reOffDir  = regexp.MustCompile(`(?m)^OFFSITE_DIR=(/Volumes/.+)$`)
	reBackDir = regexp.MustCompile(`(?m)^BACKUP_DIR=(/Volumes/[A-Za-z0-9._@+ -]{1,80}(?:/[A-Za-z0-9._@+ -]{1,80}){0,3})$`)
)

// backupSchedule reads backup.conf: whether the automatic schedule is on, and every how many days. Damaged/missing = on, daily.
func backupSchedule(home string) (auto bool, every int) {
	auto, every = true, 1
	b, err := os.ReadFile(filepath.Join(home, ".config/macminiops/backup.conf"))
	if err != nil {
		return
	}
	if m := reEnabled.FindSubmatch(b); m != nil {
		auto = string(m[1]) == "1"
	}
	if m := reEvery.FindSubmatch(b); m != nil {
		if n, e := strconv.Atoi(string(m[1])); e == nil && n >= 1 && n <= 30 {
			every = n
		}
	}
	return
}

func offsiteInfo(home string, now int64) *OffsiteInfo {
	cfg := filepath.Join(home, ".config/macminiops")
	b, err := os.ReadFile(filepath.Join(cfg, "backup-dest.conf"))
	if err != nil {
		return &OffsiteInfo{}
	}
	m := reOffDir.FindSubmatch(b)
	if m == nil {
		return &OffsiteInfo{}
	}
	dir := strings.TrimSpace(string(m[1]))
	o := &OffsiteInfo{Configured: true}
	var last struct {
		OK    bool   `json:"ok"`
		Name  string `json:"name"`
		Dir   string `json:"dir"`
		At    int64  `json:"at"`
		Error string `json:"error"`
	}
	lb, err := os.ReadFile(filepath.Join(cfg, "offsite-last.json"))
	if err != nil || json.Unmarshal(lb, &last) != nil || last.Dir != dir {
		o.Error = "belum pernah tersalin"
		return o
	}
	if !last.OK {
		o.Error = last.Error
		return o
	}
	if now-last.At > offsiteMaxStaleDays*86400 {
		o.Error = "salinan terakhir lebih dari 14 hari lalu"
		return o
	}
	if st, e := os.Stat(filepath.Join(dir, "macmini-backup", last.Name)); e != nil || !st.IsDir() {
		o.Error = "disk tujuan tidak terpasang atau salinan hilang"
		return o
	}
	o.OK = true
	return o
}

// backupLocation: the active backup location from backup-dest.conf ("" = internal disk). A value that does not match the pattern counts as internal.
func backupLocation(home string) string {
	b, err := os.ReadFile(filepath.Join(home, ".config/macminiops/backup-dest.conf"))
	if err != nil {
		return ""
	}
	m := reBackDir.FindSubmatch(b)
	if m == nil || strings.Contains(string(m[1]), "..") {
		return ""
	}
	return string(m[1])
}

// isMountedDir: the location folder exists AND its volume /Volumes/<disk> is really mounted (a different device than /Volumes), not a leftover empty folder.
func isMountedDir(loc string) bool {
	parts := strings.Split(loc, "/") // "", "Volumes", "<disk>", ...
	if len(parts) < 3 {
		return false
	}
	vol := "/Volumes/" + parts[2]
	var a, b syscall.Stat_t
	if syscall.Stat(vol, &a) != nil || syscall.Stat("/Volumes", &b) != nil || a.Dev == b.Dev {
		return false
	}
	st, err := os.Stat(loc)
	return err == nil && st.IsDir()
}

// databaseNames: names of the database engines for display; the order and the ids are the same as dbver.DUMPS in cli.
func databaseNames(ids []string) (out []string) {
	for _, e := range [][2]string{{"pgsql", "PostgreSQL"}, {"mysql", "MySQL"}, {"mariadb", "MariaDB"}} {
		if slices.Contains(ids, e[0]) {
			out = append(out, e[1])
		}
	}
	for _, id := range ids { // a Docker app: docker:<project>
		if app, ok := strings.CutPrefix(id, "docker:"); ok && dockerProjectRE.MatchString(app) {
			out = append(out, app+" (Docker)")
		}
	}
	return out
}

var dockerProjectRE = regexp.MustCompile(`^[a-z0-9][a-z0-9_-]{0,60}$`)

// forUpdate: the mark of a backup that was made for an update (backup.sh, backuploc.purpose).
const forUpdate = "update"

// readManifest: the database engines that were left out of one backup, and whether it was made for an update. Old backups record neither: they are complete and
// ordinary.
func readManifest(dir string) (skipped []string, update bool) {
	b, err := os.ReadFile(filepath.Join(dir, "manifest.json"))
	if err != nil {
		return nil, false
	}
	var m struct {
		Skipped []string `json:"skipped"`
		Purpose string   `json:"purpose"`
	}
	if json.Unmarshal(b, &m) != nil {
		return nil, false
	}
	return databaseNames(m.Skipped), m.Purpose == forUpdate
}

// catalogNewest: the newest backup recorded in the catalog (internal disk) for one location; used when the disk of that location is unplugged. Nil = none.
func catalogNewest(home, loc string) *BackupInfo {
	b, err := os.ReadFile(filepath.Join(home, ".config/macminiops/backup-catalog.json"))
	if err != nil {
		return nil
	}
	var c struct {
		Items []struct {
			Loc     string   `json:"loc"`
			Name    string   `json:"name"`
			At      int64    `json:"at"`
			Skipped []string `json:"skipped"`
			Purpose string   `json:"purpose"`
		} `json:"items"`
	}
	if json.Unmarshal(b, &c) != nil {
		return nil
	}
	out, regular := &BackupInfo{}, ""
	for _, i := range c.Items {
		if i.Loc != loc {
			continue
		}
		out.Count++
		if i.Name > out.Name {
			out.Name, out.At, out.Skipped = i.Name, i.At, databaseNames(i.Skipped)
		}
		if i.Name > regular && i.Purpose != forUpdate {
			regular, out.RegularAt = i.Name, i.At
		}
	}
	if out.Count == 0 {
		return nil
	}
	return out
}
