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

// OffsiteInfo: keadaan salinan offsite (disk eksternal). Sumber kebenaran sama dengan `lab backup dest status`:
// catatan sinkron terakhir dari backup.sh (offsite-last.json) + tujuan di backup-dest.conf.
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

// backupSchedule membaca backup.conf: jadwal otomatis aktif atau tidak, dan tiap berapa hari. Rusak/tidak ada = aktif, harian.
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

// backupLocation: lokasi backup aktif dari backup-dest.conf ("" = disk internal). Nilai yang tidak lolos pola dianggap internal.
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

// isMountedDir: folder lokasi ada DAN volume /Volumes/<disk>-nya benar-benar terpasang (beda perangkat dari /Volumes), bukan sisa folder kosong.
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

// databaseNames: nama mesin database untuk ditampilkan; urutan dan id sama dengan dbver.DUMPS di cli.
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

// manifestSkipped: mesin database yang tidak ikut satu backup. Backup lama tidak mencatatnya: isinya selalu lengkap.
func manifestSkipped(dir string) []string {
	b, err := os.ReadFile(filepath.Join(dir, "manifest.json"))
	if err != nil {
		return nil
	}
	var m struct {
		Skipped []string `json:"skipped"`
	}
	if json.Unmarshal(b, &m) != nil {
		return nil
	}
	return databaseNames(m.Skipped)
}

// catalogNewest: backup terbaru yang tercatat di katalog (disk internal) untuk satu lokasi; dipakai saat disk lokasinya dicabut.
func catalogNewest(home, loc string) (at int64, name string, count int, skipped []string) {
	b, err := os.ReadFile(filepath.Join(home, ".config/macminiops/backup-catalog.json"))
	if err != nil {
		return
	}
	var c struct {
		Items []struct {
			Loc     string   `json:"loc"`
			Name    string   `json:"name"`
			At      int64    `json:"at"`
			Skipped []string `json:"skipped"`
		} `json:"items"`
	}
	if json.Unmarshal(b, &c) != nil {
		return
	}
	for _, i := range c.Items {
		if i.Loc != loc {
			continue
		}
		count++
		if i.Name > name {
			name, at, skipped = i.Name, i.At, databaseNames(i.Skipped)
		}
	}
	return
}
