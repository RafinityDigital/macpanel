package store

import (
	"database/sql"
	"errors"
	"regexp"
	"strings"
	"time"
)

// Status job. "antre" = menunggu giliran (aksi panjang berbagi satu kunci), "berjalan" = sedang dieksekusi.
const (
	JobQueued  = "antre"
	JobRunning = "berjalan"
	// JobPartial: sebagian berhasil (lab keluar dengan kode 3 pada aksi yang mendukungnya, mis. update_apply).
	JobPartial = "sebagian"
)

var layerRE = regexp.MustCompile(`^\s*([0-9a-f]{12})\s+(?:Pulling fs layer|Waiting|Downloading|Verifying Checksum|Download complete|Extracting|Pull complete|Already exists)\b`)

// CompactProgress membuang pengulangan baris progres tarik image Docker: tiap layer hanya disimpan baris terakhirnya.
// Satu pemasangan bisa menulis ratusan KB baris "Downloading ..." yang hampir sama; riwayat hanya perlu hasil akhirnya.
func CompactProgress(out string) string {
	if !strings.Contains(out, "\n") {
		return out
	}
	lines := strings.Split(out, "\n")
	last := map[string]int{}
	for i, l := range lines {
		if m := layerRE.FindStringSubmatch(l); m != nil {
			last[m[1]] = i
		}
	}
	if len(last) == 0 {
		return out
	}
	keep := make([]string, 0, len(lines))
	for i, l := range lines {
		if m := layerRE.FindStringSubmatch(l); m != nil && last[m[1]] != i {
			continue
		}
		keep = append(keep, l)
	}
	return strings.Join(keep, "\n")
}

// FinishJob menutup job dan mencatat waktu selesai. Keluaran dipadatkan (lihat CompactProgress).
func (s *Store) FinishJob(id int64, status string, code int, out string, now time.Time) {
	_, _ = s.DB.Exec("UPDATE jobs SET status=?, code=?, output=?, ended=? WHERE id=?", status, code, CompactProgress(out), now.Unix(), id)
}

// MarkJobStarted memindahkan job dari antre ke berjalan.
func (s *Store) MarkJobStarted(id int64, now time.Time) {
	_, _ = s.DB.Exec("UPDATE jobs SET status=?, started=? WHERE id=? AND status=?", JobRunning, now.Unix(), id, JobQueued)
}

// SetJobProgress menyimpan keluaran sementara selagi job berjalan. Tidak berpengaruh bila job sudah selesai.
func (s *Store) SetJobProgress(id int64, out string) {
	_, _ = s.DB.Exec("UPDATE jobs SET output=? WHERE id=? AND status=?", out, id, JobRunning)
}

// MarkStaleJobs menandai job yang masih antre/berjalan saat panel baru start (prosesnya sudah mati bersama panel).
func (s *Store) MarkStaleJobs(now time.Time) {
	_, _ = s.DB.Exec("UPDATE jobs SET status='terputus', ended=? WHERE status IN ('berjalan','antre')", now.Unix())
}

const jobCols = "id,at,usr,action,status,code,output,started,ended,length(output)"

func scanJob(r interface{ Scan(...any) error }) (JobRow, error) {
	var j JobRow
	err := r.Scan(&j.ID, &j.At, &j.User, &j.Action, &j.Status, &j.Code, &j.Output, &j.Started, &j.Ended, &j.Size)
	return j, err
}

func (s *Store) GetJob(id int64) *JobRow {
	j, err := scanJob(s.DB.QueryRow("SELECT "+jobCols+" FROM jobs WHERE id=?", id))
	if err != nil {
		return nil
	}
	return &j
}

// AddJob menambah job. berjalan: mulai sekarang; antre: belum mulai; selain itu dianggap selesai seketika.
func (s *Store) AddJob(usr, action, status, output string, code int, now time.Time) int64 {
	var started, ended int64
	switch status {
	case JobQueued:
	case JobRunning:
		started = now.Unix()
	default:
		started, ended = now.Unix(), now.Unix()
	}
	r, err := s.DB.Exec("INSERT INTO jobs(at,usr,action,status,code,output,started,ended) VALUES(?,?,?,?,?,?,?,?)", now.Unix(), usr, Clean(action, 200), status, code, CompactProgress(output), started, ended)
	if err != nil {
		return 0
	}
	id, _ := r.LastInsertId()
	return id
}

type JobRow struct {
	ID      int64  `json:"id"`
	At      int64  `json:"at"`
	User    string `json:"user"`
	Action  string `json:"action"`
	Status  string `json:"status"`
	Code    int    `json:"code"`
	Output  string `json:"output"`
	Started int64  `json:"started"`
	Ended   int64  `json:"ended"`
	Size    int    `json:"size"`
}

// ListJobs mengembalikan n job terbaru (tanpa keluaran).
func (s *Store) ListJobs(n int) []JobRow {
	pg, _ := s.JobsPage(PageReq{Limit: n})
	return pg.Rows
}

// ActiveJobs: job yang antre atau berjalan, terlama dulu (urutan giliran). Tanpa keluaran.
func (s *Store) ActiveJobs() []JobRow {
	rows, err := s.DB.Query("SELECT " + strings.Replace(jobCols, "output", "''", 1) + " FROM jobs WHERE status IN ('berjalan','antre') ORDER BY id LIMIT 50")
	if err != nil {
		return nil
	}
	defer rows.Close()
	var out []JobRow
	for rows.Next() {
		if j, err := scanJob(rows); err == nil {
			out = append(out, j)
		}
	}
	return out
}

// JobsPage: halaman riwayat job, terbaru dulu. Q mencari di user, aksi, dan status (bukan di keluaran).
// Keluaran sengaja tidak dikirim di daftar (bisa ratusan KB per baris); ambil lewat GetJob.
func (s *Store) JobsPage(p PageReq) (Page[JobRow], error) {
	return paged(s, "jobs", strings.Replace(jobCols, "output", "''", 1), []string{"usr", "action", "status"}, p,
		func(r interface{ Scan(...any) error }) (JobRow, int64, error) {
			j, err := scanJob(r)
			return j, j.ID, err
		})
}

// PruneJobs membuang job selesai yang lebih tua dari before, menyisakan keepMin terbaru. Job antre/berjalan tidak disentuh.
func (s *Store) PruneJobs(before int64, keepMin int) (int64, error) {
	if keepMin < 1 {
		keepMin = 1
	}
	r, err := s.DB.Exec(`DELETE FROM jobs WHERE at<? AND status NOT IN ('berjalan','antre') AND id NOT IN (SELECT id FROM jobs ORDER BY id DESC LIMIT ?)`, before, keepMin)
	if err != nil {
		return 0, err
	}
	return r.RowsAffected()
}

// Status job yang dihitung gagal: kode keluar bukan 0, melewati batas waktu, atau terputus karena panel berhenti.
// "sebagian" ikut dihitung: hasilnya perlu dibaca dan ditindaklanjuti.
var JobFailedStatuses = []string{"gagal", "timeout", "terputus", JobPartial}

// DeleteJob menghapus satu job yang sudah selesai. false bila tidak ada atau masih antre/berjalan (keluarannya masih ditulis).
func (s *Store) DeleteJob(id int64) (bool, error) {
	r, err := s.DB.Exec("DELETE FROM jobs WHERE id=? AND status NOT IN (?,?)", id, JobRunning, JobQueued)
	if err != nil {
		return false, err
	}
	n, _ := r.RowsAffected()
	return n == 1, nil
}

// DeleteJobs menghapus banyak job sekaligus. scope "failed" = hanya yang gagal; "done" = semua yang sudah selesai.
// Job antre/berjalan tidak pernah dihapus.
func (s *Store) DeleteJobs(scope string) (int64, error) {
	var r sql.Result
	var err error
	switch scope {
	case "failed":
		r, err = s.DB.Exec("DELETE FROM jobs WHERE status IN (?,?,?,?)", JobFailedStatuses[0], JobFailedStatuses[1], JobFailedStatuses[2], JobFailedStatuses[3])
	case "done":
		r, err = s.DB.Exec("DELETE FROM jobs WHERE status NOT IN (?,?)", JobRunning, JobQueued)
	default:
		return 0, errors.New("scope tidak dikenal")
	}
	if err != nil {
		return 0, err
	}
	return r.RowsAffected()
}
