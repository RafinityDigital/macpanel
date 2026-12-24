package store

import (
	"database/sql"
	"errors"
	"slices"
	"strconv"
	"strings"
	"time"
)

// Keamanan login: metadata sesi (User-Agent, IP), riwayat login dari tabel audit, dan pelacakan perangkat/IP
// yang pernah dipakai login (untuk peringatan "login dari perangkat baru", sekali per perangkat).

const loginSchema = `
CREATE TABLE IF NOT EXISTS login_seen(usr TEXT NOT NULL, ip TEXT NOT NULL, first INTEGER NOT NULL, PRIMARY KEY(usr, ip));
CREATE TABLE IF NOT EXISTS login_new(id INTEGER PRIMARY KEY, at INTEGER NOT NULL, usr TEXT NOT NULL, ip TEXT NOT NULL,
  ua TEXT NOT NULL, ack INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS login_new_at ON login_new(at);
`

// SessionMigrations: kolom metadata sesi (ditambahkan setelah tabel sessions ada).
var SessionMigrations = []string{
	"ALTER TABLE sessions ADD COLUMN ua TEXT NOT NULL DEFAULT ''",
	"ALTER TABLE sessions ADD COLUMN ip TEXT NOT NULL DEFAULT ''",
}

// Aksi audit yang membentuk riwayat login. login_pwd_ok (kata sandi benar, menunggu 2FA) bukan login selesai.
var (
	LoginOKActions     = []string{"login_ok", "login_ok_no2fa", "login_trusted"}
	LoginFailActions   = []string{"login_fail", "totp_fail"}
	LoginLockedActions = []string{"login_locked", "totp_locked"}
	LogoutActions      = []string{"logout"}
)

// SetSessionMeta menyimpan User-Agent (dipotong) dan IP klien saat sesi dibuat.
func (s *Store) SetSessionMeta(id, ua, ip string) {
	_, _ = s.DB.Exec("UPDATE sessions SET ua=?, ip=? WHERE id=?", Clean(ua, 300), Clean(ip, 45), id)
}

type SessionRow struct {
	ID       int64 // rowid: pengenal publik, bukan hash token
	Key      string
	UA       string
	IP       string
	Created  int64
	LastSeen int64
	Expires  int64
}

// IdleChoices: pilihan lama tanpa sentuhan (menit) sebelum sesi berakhir. Yang terpanjang sama dengan AbsTTL, jadi di sana hanya batas mutlak yang berlaku.
var IdleChoices = []int{15, 30, 60, 240, 720}

const kIdle = "session_idle_minutes"

// IdleTTL: lama tanpa sentuhan sebelum sesi berakhir, sama untuk semua akun. Dibaca dari pengaturan tiap kali, jadi perubahan dari panel atau dari
// `panel settings set` langsung berlaku untuk sesi yang sedang berjalan. Koneksi SQLite hanya satu: panggil SEBELUM membuka rows.
func (s *Store) IdleTTL() time.Duration {
	n, err := strconv.Atoi(s.Setting(kIdle, ""))
	if err != nil || !slices.Contains(IdleChoices, n) {
		return DefaultIdle
	}
	return time.Duration(n) * time.Minute
}

// ErrIdleChoice: lama yang diminta bukan salah satu IdleChoices.
var ErrIdleChoice = errors.New("lama sesi: 15, 30, 60, 240, atau 720 menit")

// SetIdleTTL menyimpan lama yang baru (menit) untuk semua akun. Sesi yang sudah berakhir menurut lama yang sekarang dihapus dulu: barisnya tersisa
// sampai cookie-nya dipakai lagi, jadi tanpa ini menaikkan batas menghidupkan kembali browser yang sudah lama ditinggalkan.
func (s *Store) SetIdleTTL(minutes int, now time.Time) error {
	if !slices.Contains(IdleChoices, minutes) {
		return ErrIdleChoice
	}
	ended := now.Add(-s.IdleTTL()).Unix()
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer tx.Rollback()
	if _, err := tx.Exec("DELETE FROM sessions WHERE stage='full' AND last_seen<=?", ended); err != nil {
		return err
	}
	if _, err := tx.Exec("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", kIdle, strconv.Itoa(minutes)); err != nil {
		return err
	}
	return tx.Commit()
}

// LiveSessions: sesi penuh milik user yang masih hidup (belum kedaluwarsa dan belum menganggur melewati IdleTTL),
// terbaru dipakai dulu. Definisinya sama dengan GetSession dan jumlah sesi di daftar akun.
func (s *Store) LiveSessions(uid int64, now time.Time) []SessionRow {
	out := []SessionRow{}
	rows, err := s.DB.Query(`SELECT rowid,id,ua,ip,created,last_seen,expires FROM sessions
	  WHERE user_id=? AND stage='full' AND expires>? AND last_seen>? ORDER BY last_seen DESC, rowid DESC`, uid, now.Unix(), now.Add(-s.IdleTTL()).Unix())
	if err != nil {
		return out
	}
	defer rows.Close()
	for rows.Next() {
		var r SessionRow
		if rows.Scan(&r.ID, &r.Key, &r.UA, &r.IP, &r.Created, &r.LastSeen, &r.Expires) == nil {
			out = append(out, r)
		}
	}
	return out
}

// RevokeSession menghapus satu sesi milik user (berdasarkan rowid), kecuali sesi keep. Mengembalikan baris yang dihapus.
func (s *Store) RevokeSession(uid, rowid int64, keep string) (SessionRow, bool) {
	var r SessionRow
	if err := s.DB.QueryRow("SELECT rowid,id,ua,ip,created,last_seen,expires FROM sessions WHERE rowid=? AND user_id=? AND stage='full'", rowid, uid).
		Scan(&r.ID, &r.Key, &r.UA, &r.IP, &r.Created, &r.LastSeen, &r.Expires); err != nil || r.Key == keep {
		return r, false
	}
	res, err := s.DB.Exec("DELETE FROM sessions WHERE rowid=? AND user_id=? AND id<>?", rowid, uid, keep)
	if err != nil {
		return r, false
	}
	n, _ := res.RowsAffected()
	return r, n == 1
}

// RevokeOtherSessions menghapus semua sesi user kecuali keep; mengembalikan jumlah sesi hidup yang dikeluarkan.
func (s *Store) RevokeOtherSessions(uid int64, keep string, now time.Time) (int, error) {
	var n int
	_ = s.DB.QueryRow("SELECT COUNT(*) FROM sessions WHERE user_id=? AND id<>? AND stage='full' AND expires>? AND last_seen>?", uid, keep, now.Unix(), now.Add(-s.IdleTTL()).Unix()).Scan(&n)
	_, err := s.DB.Exec("DELETE FROM sessions WHERE user_id=? AND id<>?", uid, keep)
	return n, err
}

// LoginReq: filter riwayat login. Result: "" (semua) | ok | fail | locked | logout. User kosong = semua akun.
type LoginReq struct {
	Limit  int
	Cursor int64
	Since  int64
	Result string
	User   string
}

func placeholders(n int) string { return strings.TrimSuffix(strings.Repeat("?,", n), ",") }

// LoginActions mengembalikan aksi audit untuk filter hasil (nil bila filter tidak dikenal).
func LoginActions(result string) []string {
	switch result {
	case "":
		return append(append(append(append([]string{}, LoginOKActions...), LoginFailActions...), LoginLockedActions...), LogoutActions...)
	case "ok":
		return LoginOKActions
	case "fail":
		return LoginFailActions
	case "locked":
		return LoginLockedActions
	case "logout":
		return LogoutActions
	}
	return nil
}

// LoginPage: halaman riwayat login dari tabel audit, terbaru dulu (cursor = id audit, sama seperti AuditPage).
func (s *Store) LoginPage(p LoginReq) (Page[AuditRow], error) {
	out := Page[AuditRow]{Rows: []AuditRow{}}
	acts := LoginActions(p.Result)
	where := " WHERE action IN (" + placeholders(len(acts)) + ") AND at>=?"
	args := []any{}
	for _, a := range acts {
		args = append(args, a)
	}
	args = append(args, p.Since)
	if p.User != "" {
		where += " AND usr=?"
		args = append(args, p.User)
	}
	if err := s.DB.QueryRow("SELECT COUNT(*) FROM audit"+where, args...).Scan(&out.Total); err != nil {
		return out, err
	}
	if p.Cursor > 0 {
		where += " AND id<?"
		args = append(args, p.Cursor)
	}
	lim := PageReq{Limit: p.Limit}.limit()
	args = append(args, lim+1)
	rows, err := s.DB.Query("SELECT id,at,usr,action,detail,ip FROM audit"+where+" ORDER BY id DESC LIMIT ?", args...)
	if err != nil {
		return out, err
	}
	defer rows.Close()
	var lastID int64
	for rows.Next() {
		var a AuditRow
		if err := rows.Scan(&a.ID, &a.At, &a.User, &a.Action, &a.Detail, &a.IP); err != nil {
			return out, err
		}
		if len(out.Rows) == lim {
			out.Next = lastID
			break
		}
		out.Rows = append(out.Rows, a)
		lastID = a.ID
	}
	return out, rows.Err()
}

// LoginFailStats: percobaan login gagal dan blokir sejak waktu tertentu (semua akun), dengan IP dan akun terakhir.
type LoginFailStats struct {
	Fails, Locked    int
	LastIP, LastUser string
	LastAt           int64
}

func (s *Store) LoginFailures(since int64) LoginFailStats {
	var st LoginFailStats
	acts := append(append([]string{}, LoginFailActions...), LoginLockedActions...)
	args := []any{since}
	for _, a := range acts {
		args = append(args, a)
	}
	rows, err := s.DB.Query("SELECT at,usr,action,ip FROM audit WHERE at>=? AND action IN ("+placeholders(len(acts))+") ORDER BY id", args...)
	if err != nil {
		return st
	}
	defer rows.Close()
	for rows.Next() {
		var at int64
		var usr, act, ip string
		if rows.Scan(&at, &usr, &act, &ip) != nil {
			continue
		}
		if act == "login_locked" || act == "totp_locked" {
			st.Locked++
		} else {
			st.Fails++
		}
		st.LastAt, st.LastIP, st.LastUser = at, ip, usr
	}
	return st
}

// LoginNewWindow: berapa lama login dari perangkat baru tampil sebagai peringatan (kecuali sudah ditandai dikenali).
const LoginNewWindow = 24 * time.Hour

// NoteLogin mencatat IP login berhasil untuk user. Mengembalikan true bila IP ini belum pernah dipakai user itu
// DAN user sudah punya riwayat (login pertama sebuah akun, atau pertama sejak fitur ini ada, menjadi patokan dan
// tidak diperingatkan). Riwayat awal diambil dari audit, supaya pembaruan panel tidak memicu peringatan palsu.
// Harus dipanggil sebelum baris audit login ini ditulis.
func (s *Store) NoteLogin(usr, ip, ua string, now time.Time) bool {
	usr, ip = Clean(usr, 40), Clean(ip, 45)
	if usr == "" || ip == "" {
		return false
	}
	var n int
	_ = s.DB.QueryRow("SELECT COUNT(*) FROM login_seen WHERE usr=?", usr).Scan(&n)
	if n == 0 {
		args := []any{usr, usr}
		for _, a := range LoginOKActions {
			args = append(args, a)
		}
		_, _ = s.DB.Exec("INSERT OR IGNORE INTO login_seen(usr,ip,first) SELECT ?, ip, MIN(at) FROM audit WHERE usr=? AND ip<>'' AND action IN ("+placeholders(len(LoginOKActions))+") GROUP BY ip", args...)
		_ = s.DB.QueryRow("SELECT COUNT(*) FROM login_seen WHERE usr=?", usr).Scan(&n)
	}
	res, err := s.DB.Exec("INSERT OR IGNORE INTO login_seen(usr,ip,first) VALUES(?,?,?)", usr, ip, now.Unix())
	if err != nil {
		return false
	}
	added, _ := res.RowsAffected()
	if added == 0 || n == 0 {
		return false
	}
	_, _ = s.DB.Exec("DELETE FROM login_new WHERE at<?", now.Add(-90*24*time.Hour).Unix())
	_, _ = s.DB.Exec("INSERT INTO login_new(at,usr,ip,ua) VALUES(?,?,?,?)", now.Unix(), usr, ip, Clean(ua, 60))
	return true
}

type NewLogin struct {
	ID   int64  `json:"id"`
	At   int64  `json:"at"`
	User string `json:"user"`
	IP   string `json:"ip"`
	UA   string `json:"-"` // detail UA ringkas (core.UADetail)
}

// NewLogins: login dari perangkat baru sejak since yang belum ditandai dikenali. user kosong = semua akun.
func (s *Store) NewLogins(since int64, user string) []NewLogin {
	out := []NewLogin{}
	q, args := "SELECT id,at,usr,ip,ua FROM login_new WHERE ack=0 AND at>=?", []any{since}
	if user != "" {
		q += " AND usr=?"
		args = append(args, user)
	}
	rows, err := s.DB.Query(q+" ORDER BY id DESC LIMIT 20", args...)
	if err != nil {
		return out
	}
	defer rows.Close()
	for rows.Next() {
		var r NewLogin
		if rows.Scan(&r.ID, &r.At, &r.User, &r.IP, &r.UA) == nil {
			out = append(out, r)
		}
	}
	return out
}

// AckNewLogin menandai login baru sebagai dikenali. user kosong = boleh milik siapa saja (admin).
func (s *Store) AckNewLogin(id int64, user string) bool {
	var res sql.Result
	var err error
	if user == "" {
		res, err = s.DB.Exec("UPDATE login_new SET ack=1 WHERE id=? AND ack=0", id)
	} else {
		res, err = s.DB.Exec("UPDATE login_new SET ack=1 WHERE id=? AND usr=? AND ack=0", id, user)
	}
	if err != nil {
		return false
	}
	n, _ := res.RowsAffected()
	return n == 1
}
