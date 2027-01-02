package store

import (
	"database/sql"
	"errors"
	"slices"
	"strconv"
	"strings"
	"time"
)

// Sign-in security: session metadata (User-Agent, IP), sign-in history from the audit table, and tracking of devices/IPs that have been used to sign in (for
// the alert "sign-in from a new device", once per device).

const loginSchema = `
CREATE TABLE IF NOT EXISTS login_seen(usr TEXT NOT NULL, ip TEXT NOT NULL, first INTEGER NOT NULL, PRIMARY KEY(usr, ip));
CREATE TABLE IF NOT EXISTS login_new(id INTEGER PRIMARY KEY, at INTEGER NOT NULL, usr TEXT NOT NULL, ip TEXT NOT NULL,
  ua TEXT NOT NULL, ack INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS login_new_at ON login_new(at);
`

// SessionMigrations: columns for session metadata (added after the sessions table already existed).
var SessionMigrations = []string{
	"ALTER TABLE sessions ADD COLUMN ua TEXT NOT NULL DEFAULT ''",
	"ALTER TABLE sessions ADD COLUMN ip TEXT NOT NULL DEFAULT ''",
}

// Audit actions that make up the sign-in history. login_pwd_ok (correct password, waiting for 2FA) is not a completed sign-in.
var (
	LoginOKActions     = []string{"login_ok", "login_ok_no2fa", "login_trusted"}
	LoginFailActions   = []string{"login_fail", "totp_fail"}
	LoginLockedActions = []string{"login_locked", "totp_locked"}
	LogoutActions      = []string{"logout"}
)

// Also about signing in, but not in that history: the step before 2FA, a device that is trusted from that sign-in on, and a token that was refused. The last one
// belongs to no account; its name there is "token".
const (
	LoginPwdAction  = "login_pwd_ok"
	TrustAddAction  = "trust_add"
	TokenFailAction = "token_fail"
)

// LoginAlert is how the ID of every alert about signing in starts, and LoginNewAlert that of one about a new device, with the id in login_new behind it.
const (
	LoginAlert    = "login-"
	LoginNewAlert = LoginAlert + "new-"
)

// withoutOthersLogins: the rows of the audit table that an account may read when it may not see who else signs in: everything, but of the sign-ins only its own.
// A name that was mistyped is nobody's, and can be a password.
func withoutOthersLogins(user string) (cond string, args []any) {
	acts := append(LoginActions(""), LoginPwdAction, TrustAddAction)
	args = append(args, TokenFailAction)
	for _, a := range acts {
		args = append(args, a)
	}
	return "(action<>? AND (action NOT IN (" + placeholders(len(acts)) + ") OR usr=?))", append(args, user)
}

// SetSessionMeta stores the User-Agent (truncated) and the IP of the client when a session is created.
func (s *Store) SetSessionMeta(id, ua, ip string) {
	_, _ = s.DB.Exec("UPDATE sessions SET ua=?, ip=? WHERE id=?", Clean(ua, 300), Clean(ip, 45), id)
}

type SessionRow struct {
	ID       int64 // rowid: a public identifier, not the token hash
	Key      string
	UA       string
	IP       string
	Created  int64
	LastSeen int64
	Expires  int64
}

// IdleChoices: choices for the time without a touch (minutes) before a session ends. The longest equals AbsTTL, so there only the absolute limit applies.
var IdleChoices = []int{15, 30, 60, 240, 720}

const kIdle = "session_idle_minutes"

// IdleTTL: the time without a touch before a session ends, the same for all accounts. Read from the settings every time, so a change made in the panel or with
// `panel settings set` takes effect right away for running sessions. There is only one SQLite connection: call this BEFORE opening rows.
func (s *Store) IdleTTL() time.Duration {
	n, err := strconv.Atoi(s.Setting(kIdle, ""))
	if err != nil || !slices.Contains(IdleChoices, n) {
		return DefaultIdle
	}
	return time.Duration(n) * time.Minute
}

// ErrIdleChoice: the requested time is not one of IdleChoices.
var ErrIdleChoice = errors.New("lama sesi: 15, 30, 60, 240, atau 720 menit")

// SetIdleTTL stores the new time (minutes) for all accounts. Sessions that have already ended under the current time are deleted first: their row stays until
// their cookie is used again, so without this, raising the limit would bring long abandoned browsers back to life.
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

// LiveSessions: full sessions of a user that are still alive (not expired and not idle beyond IdleTTL), most recently used first. Same definition as GetSession
// and the session count in the account list.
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

// RevokeSession deletes one session of a user (by rowid), except the session keep. Returns the deleted row.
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

// RevokeOtherSessions deletes all sessions of a user except keep; returns the number of live sessions that were signed out.
func (s *Store) RevokeOtherSessions(uid int64, keep string, now time.Time) (int, error) {
	var n int
	_ = s.DB.QueryRow("SELECT COUNT(*) FROM sessions WHERE user_id=? AND id<>? AND stage='full' AND expires>? AND last_seen>?", uid, keep, now.Unix(), now.Add(-s.IdleTTL()).Unix()).Scan(&n)
	_, err := s.DB.Exec("DELETE FROM sessions WHERE user_id=? AND id<>?", uid, keep)
	return n, err
}

// LoginReq: filter for the sign-in history. Result: "" (all) | ok | fail | locked | logout. An empty User = all accounts.
type LoginReq struct {
	Limit  int
	Cursor int64
	Since  int64
	Result string
	User   string
}

func placeholders(n int) string { return strings.TrimSuffix(strings.Repeat("?,", n), ",") }

// LoginActions returns the audit actions for a result filter (nil when the filter is unknown).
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

// LoginPage: a page of the sign-in history from the audit table, newest first (cursor = audit id, same as AuditPage).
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

// LoginFailStats: failed sign-in attempts and lockouts since a given time, with the last IP and account.
type LoginFailStats struct {
	Fails, Locked    int
	LastIP, LastUser string
	LastAt           int64
}

// LoginFailures: an empty user = all accounts, and names that do not exist.
func (s *Store) LoginFailures(since int64, user string) LoginFailStats {
	var st LoginFailStats
	acts := append(append([]string{}, LoginFailActions...), LoginLockedActions...)
	args := []any{since, user, user}
	for _, a := range acts {
		args = append(args, a)
	}
	rows, err := s.DB.Query("SELECT at,usr,action,ip FROM audit WHERE at>=? AND (?='' OR usr=?) AND action IN ("+placeholders(len(acts))+") ORDER BY id", args...)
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

// LoginNewWindow: how long a sign-in from a new device shows up as an alert (unless it was marked as recognized).
const LoginNewWindow = 24 * time.Hour

// NoteLogin records the IP of a successful sign-in of a user. Returns true when the user has never used this IP AND already has a history (the first sign-in of
// an account, or the first one since this feature was added, becomes the baseline and raises no alert). The initial history is taken from the audit log, so
// that a panel update does not trigger false alerts. Must be called before the audit row of this sign-in is written.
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

// NewLogins: sign-ins from a new device, starting at `since`, that are not marked as recognized yet. An empty user = all accounts.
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

// AckNewLogin marks a new sign-in as recognized. An empty user = it may belong to anyone (admin).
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
