package store

import (
	"database/sql"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/crypto"
	_ "modernc.org/sqlite"
)

const schema = `
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, pass_hash TEXT NOT NULL,
  totp_enc BLOB NOT NULL, totp_last INTEGER NOT NULL DEFAULT 0, disabled INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS recovery(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  hash TEXT NOT NULL, used INTEGER);
CREATE INDEX IF NOT EXISTS rec_idx ON recovery(user_id, hash);
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  stage TEXT NOT NULL, csrf TEXT NOT NULL, created INTEGER NOT NULL, last_seen INTEGER NOT NULL, expires INTEGER NOT NULL,
  stepup INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS attempts(id INTEGER PRIMARY KEY, k TEXT NOT NULL, at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS att_k ON attempts(k, at);
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, at INTEGER NOT NULL, usr TEXT NOT NULL, action TEXT NOT NULL,
  status TEXT NOT NULL, code INTEGER NOT NULL, output TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS conf_versions(id INTEGER PRIMARY KEY, site TEXT NOT NULL, at INTEGER NOT NULL, usr TEXT NOT NULL, sha TEXT NOT NULL, note TEXT NOT NULL, content TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS cv_site ON conf_versions(site, id);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, at INTEGER NOT NULL, usr TEXT NOT NULL, action TEXT NOT NULL,
  detail TEXT NOT NULL, ip TEXT NOT NULL, prev TEXT NOT NULL, hash TEXT NOT NULL);
` + roleSchema + hooksSchema + trustSchema + settingsSchema + loginSchema + alertSchema

const (
	// DefaultIdle: the time without a touch before a session ends when nothing is set. The value in effect always comes from Store.IdleTTL.
	DefaultIdle = 30 * time.Minute
	AbsTTL      = 12 * time.Hour
	PwdTTL      = 5 * time.Minute
	StepupTTL   = 15 * time.Minute
)

type Store struct {
	DB  *sql.DB
	mem memJobs
}

type Session struct {
	ID       string
	UserID   int64
	User     string
	Stage    string
	CSRF     string
	LastSeen int64
	Expires  int64
	StepUp   int64
	Role     string
	Idle     time.Duration // the limit without a touch that applied when this session was read (see IdleTTL)
	// session of an API token (no cookie): Via="token", Scope read|operate|full
	MustChange bool
	Via        string
	Scope      string
	TokenName  string
	// Only for an account with a role that an admin made (Role is RoleOperator): which role, what it allows, and what was chosen for the account.
	RoleID             int64
	RoleName, RoleSeed string
	Rights             []Right
	Access             Access
}

// Limited: an account that only reaches the sites and databases that were chosen for it, and does with them only what its role allows. Everybody but an admin and a
// read-only account is, also somebody with a role that is not known here.
func (ss *Session) Limited() bool { return ss.Role != RoleAdmin && ss.Role != RoleViewer }

// Can: the role of a limited account has this right. For an admin and a read-only account it is never what decides.
func (ss *Session) Can(r Right) bool { return ss.Limited() && slices.Contains(ss.Rights, r) }

type User struct {
	ID         int64
	Name       string
	PassHash   string
	TOTPEnc    []byte
	TOTPLast   int64
	Disabled   bool // nobody signs in with it: the account was disabled, or its role is off or gone
	TOTPOn     bool
	MustChange bool
}

// migrations adds the columns that came after the first version. Each one runs at every start; "duplicate column" means that it is there already.
func migrations() []string {
	return slices.Concat([]string{
		"ALTER TABLE users ADD COLUMN must_change INTEGER NOT NULL DEFAULT 0",
		"ALTER TABLE users ADD COLUMN totp_on INTEGER NOT NULL DEFAULT 1",
		"ALTER TABLE users ADD COLUMN totp_pending BLOB",
		"ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'admin'",
		"ALTER TABLE users ADD COLUMN display_name TEXT NOT NULL DEFAULT ''",
		"ALTER TABLE users ADD COLUMN avatar TEXT NOT NULL DEFAULT ''",
		"ALTER TABLE users ADD COLUMN lang TEXT NOT NULL DEFAULT ''",
		"ALTER TABLE users ADD COLUMN role_id INTEGER NOT NULL DEFAULT 0",
		"ALTER TABLE jobs ADD COLUMN started INTEGER NOT NULL DEFAULT 0",
		"ALTER TABLE jobs ADD COLUMN ended INTEGER NOT NULL DEFAULT 0",
	}, HWMigrations, SessionMigrations, TrafficMigrations)
}

func OpenStore(path string) (*Store, error) {
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return nil, err
	}
	if err := os.Chmod(filepath.Dir(path), 0o700); err != nil {
		return nil, err
	}
	f, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return nil, err
	}
	_ = f.Close()
	db, err := sql.Open("sqlite", "file:"+path+"?_pragma=journal_mode(WAL)&_pragma=busy_timeout(5000)&_pragma=foreign_keys(1)")
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)
	if _, err := db.Exec(netqSchema); err != nil {
		return nil, err
	}
	if _, err := db.Exec(hwSchema); err != nil {
		return nil, err
	}
	if _, err := db.Exec(metricsSchema); err != nil {
		return nil, err
	}
	if _, err := db.Exec(operatorSchema); err != nil {
		return nil, err
	}
	if _, err := db.Exec(trafficSchema); err != nil {
		return nil, err
	}
	if _, err := db.Exec(guardSchema); err != nil {
		return nil, err
	}
	if _, err := db.Exec(volSchema); err != nil {
		return nil, err
	}
	if _, err := db.Exec(uptimeSchema); err != nil {
		return nil, err
	}
	if _, err := db.Exec(installSchema); err != nil {
		return nil, err
	}
	if _, err := db.Exec(schema); err != nil {
		return nil, err
	}
	for _, m := range migrations() {
		if _, err := db.Exec(m); err != nil && !strings.Contains(err.Error(), "duplicate column") {
			return nil, err
		}
	}
	if _, err := db.Exec(fillWAFNumbers); err != nil {
		return nil, err
	}
	if err := startRoles(db, time.Now().Unix()); err != nil {
		return nil, err
	}
	return &Store{DB: db}, nil
}

func (s *Store) NewSession(uid int64, stage string, now time.Time) (string, *Session) {
	tok := crypto.RandToken()
	ttl := AbsTTL
	if stage == "pwd" {
		ttl = PwdTTL
	}
	// Abandoned sessions are never checked again (a session is only deleted when its token is used), so they are pruned at every new sign-in.
	_, _ = s.DB.Exec("DELETE FROM sessions WHERE expires<=? OR (stage='full' AND last_seen<=?)", now.Unix(), now.Add(-s.IdleTTL()).Unix())
	ss := &Session{ID: crypto.Sha256hex(tok), UserID: uid, Stage: stage, CSRF: crypto.RandToken(), LastSeen: now.Unix(), Expires: now.Add(ttl).Unix()}
	_, _ = s.DB.Exec("INSERT INTO sessions(id,user_id,stage,csrf,created,last_seen,expires) VALUES(?,?,?,?,?,?,?)",
		ss.ID, uid, stage, ss.CSRF, now.Unix(), now.Unix(), ss.Expires)
	return tok, ss
}

// GetSession: idle = how long the owner has not touched the page (0 = this request comes from the owner, or the client does not say).
func (s *Store) GetSession(tok string, now time.Time, idle time.Duration) *Session {
	if tok == "" || len(tok) > 100 {
		return nil
	}
	id := crypto.Sha256hex(tok)
	ss := &Session{ID: id, Idle: s.IdleTTL()}
	var h heldRole
	err := s.DB.QueryRow(`SELECT s.user_id,u.name,s.stage,s.csrf,s.last_seen,s.expires,s.stepup,u.must_change,`+roleCols+` FROM sessions s JOIN users u ON u.id=s.user_id`+roleJoin+
		`WHERE s.id=? AND u.disabled=0`, id).Scan(append([]any{&ss.UserID, &ss.User, &ss.Stage, &ss.CSRF, &ss.LastSeen, &ss.Expires, &ss.StepUp, &ss.MustChange}, h.dest()...)...)
	if err != nil {
		return nil
	}
	rights, ok := h.open()
	if !ok {
		return nil
	}
	ss.Role, ss.Rights = h.ref.Kind, rights
	n := now.Unix()
	if n >= ss.Expires || (ss.Stage == "full" && n-ss.LastSeen >= int64(ss.Idle.Seconds())) {
		s.DelSession(id)
		return nil
	}
	_, _ = s.DB.Exec("UPDATE sessions SET last_seen=MAX(last_seen,?) WHERE id=?", n-int64(idle.Seconds()), id)
	if ss.Limited() {
		ss.RoleID, ss.RoleName, ss.RoleSeed = h.ref.ID, h.name, h.seed
		ss.Access = s.AccessOf(ss.UserID)
	}
	return ss
}

func (s *Store) DelSession(id string) { _, _ = s.DB.Exec("DELETE FROM sessions WHERE id=?", id) }

func (s *Store) SetStepUp(id string, until time.Time) {
	_, _ = s.DB.Exec("UPDATE sessions SET stepup=? WHERE id=?", until.Unix(), id)
}

func (s *Store) AddAttempt(k string, now time.Time) {
	_, _ = s.DB.Exec("DELETE FROM attempts WHERE at<?", now.Add(-time.Hour).Unix())
	_, _ = s.DB.Exec("INSERT INTO attempts(k,at) VALUES(?,?)", k, now.Unix())
}

func (s *Store) CountAttempts(k string, since time.Time) int {
	var n int
	_ = s.DB.QueryRow("SELECT COUNT(*) FROM attempts WHERE k=? AND at>=?", k, since.Unix()).Scan(&n)
	return n
}

func (s *Store) ClearAttempts(k string) { _, _ = s.DB.Exec("DELETE FROM attempts WHERE k=?", k) }

// Limit: at most Max attempts for one key within the lockout window.
type Limit struct {
	Key string
	Max int
}

// TakeAttempts checks all limits and records one attempt per key in ONE transaction. CountAttempts followed by AddAttempt is two steps: simultaneous requests
// all pass the check before any failure is recorded, so the limit has no effect. ok=false: one of the keys is already full (or the database cannot be read) and
// nothing is recorded. ids is given to ReturnAttempts when the attempt turns out to be valid.
func (s *Store) TakeAttempts(limits []Limit, since, now time.Time) (ids []int64, ok bool) {
	tx, err := s.DB.Begin()
	if err != nil {
		return nil, false
	}
	defer tx.Rollback()
	// The first statement writes so that the write lock is taken at the start; starting with a read can fail (SQLITE_BUSY_SNAPSHOT) when a `panel ...` command
	// in the terminal writes between the two.
	if _, err := tx.Exec("DELETE FROM attempts WHERE at<?", now.Add(-time.Hour).Unix()); err != nil {
		return nil, false
	}
	for _, l := range limits {
		var n int
		if err := tx.QueryRow("SELECT COUNT(*) FROM attempts WHERE k=? AND at>=?", l.Key, since.Unix()).Scan(&n); err != nil || n >= l.Max {
			return nil, false
		}
	}
	for _, l := range limits {
		r, err := tx.Exec("INSERT INTO attempts(k,at) VALUES(?,?)", l.Key, now.Unix())
		if err != nil {
			return nil, false
		}
		id, _ := r.LastInsertId()
		ids = append(ids, id)
	}
	if tx.Commit() != nil {
		return nil, false
	}
	return ids, true
}

// ReturnAttempts deletes the attempts that TakeAttempts recorded (the attempt was valid, so it does not count).
func (s *Store) ReturnAttempts(ids []int64) {
	for _, id := range ids {
		_, _ = s.DB.Exec("DELETE FROM attempts WHERE id=?", id)
	}
}
