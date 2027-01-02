package store

import (
	"encoding/json"
	"sync"
)

// Alert history. One row = one event, from when it appears until it ends (ended 0 = still active). The read mark is kept per user and per event, together with
// its level: an event that gets worse or happens again shows up as new again.
const alertSchema = `
CREATE TABLE IF NOT EXISTS alertlog(id INTEGER PRIMARY KEY, aid TEXT NOT NULL, level TEXT NOT NULL, worst TEXT NOT NULL, body TEXT NOT NULL,
  at INTEGER NOT NULL, ended INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS alertlog_aid ON alertlog(aid, id);
CREATE TABLE IF NOT EXISTS alertread(user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  log_id INTEGER NOT NULL REFERENCES alertlog(id) ON DELETE CASCADE, level TEXT NOT NULL, PRIMARY KEY(user_id, log_id));
`

const (
	AlertKeep    = 30 * 24 * 3600 // seconds that history is kept
	AlertSame    = 600            // back this soon = the same event, not a new one
	AlertHistMax = 200
)

// AlertRow: one event. Body = the alert JSON as it is (title, detail, link, translation code).
type AlertRow struct {
	ID    int64           `json:"id"`
	Level string          `json:"level"`
	Body  json.RawMessage `json:"alert"`
	At    int64           `json:"at"`
	Ended int64           `json:"ended"`
}

// AlertNow: an alert that is active now, to be recorded.
type AlertNow struct{ ID, Level, Body string }

// AlertMark: the state of one active alert for one user.
type AlertMark struct {
	Since int64
	Read  bool
}

var alertMu sync.Mutex

// TrackAlerts brings the records in line with the list of active alerts: new ones are opened, ones that are gone are closed, old ones are cleaned up.
func (s *Store) TrackAlerts(now int64, list []AlertNow) {
	alertMu.Lock()
	defer alertMu.Unlock()
	type open struct {
		id                 int64
		level, worst, body string
	}
	cur := map[string]open{}
	rows, err := s.DB.Query("SELECT id, aid, level, worst, body FROM alertlog WHERE ended=0")
	if err != nil {
		return
	}
	for rows.Next() {
		var o open
		var aid string
		if rows.Scan(&o.id, &aid, &o.level, &o.worst, &o.body) == nil {
			cur[aid] = o
		}
	}
	_ = rows.Close()
	tx, err := s.DB.Begin()
	if err != nil {
		return
	}
	defer func() { _ = tx.Rollback() }()
	done := map[string]bool{}
	for _, a := range list {
		if done[a.ID] {
			continue
		}
		done[a.ID] = true
		o, ok := cur[a.ID]
		if !ok && tx.QueryRow("SELECT id, level, worst, body FROM alertlog WHERE aid=? AND ended>=? ORDER BY id DESC LIMIT 1", a.ID, now-AlertSame).Scan(&o.id, &o.level, &o.worst, &o.body) == nil {
			ok = true
			_, _ = tx.Exec("UPDATE alertlog SET ended=0 WHERE id=?", o.id)
		}
		if !ok {
			_, _ = tx.Exec("INSERT INTO alertlog(aid, level, worst, body, at) VALUES(?,?,?,?,?)", a.ID, a.Level, a.Level, a.Body, now)
			continue
		}
		if o.level != a.Level || o.body != a.Body {
			worst := o.worst
			if a.Level == "bad" {
				worst = "bad"
			}
			_, _ = tx.Exec("UPDATE alertlog SET level=?, worst=?, body=? WHERE id=?", a.Level, worst, a.Body, o.id)
		}
	}
	for aid, o := range cur {
		if !done[aid] {
			_, _ = tx.Exec("UPDATE alertlog SET ended=? WHERE id=?", now, o.id)
		}
	}
	_, _ = tx.Exec("DELETE FROM alertlog WHERE ended>0 AND ended<?", now-AlertKeep)
	_ = tx.Commit()
}

// AlertMarks: the state of every active alert for this user, with the alert ID as the key.
func (s *Store) AlertMarks(user int64) map[string]AlertMark {
	out := map[string]AlertMark{}
	rows, err := s.DB.Query("SELECT l.aid, l.at, l.level, COALESCE(r.level,'') FROM alertlog l LEFT JOIN alertread r ON r.log_id=l.id AND r.user_id=? WHERE l.ended=0", user)
	if err != nil {
		return out
	}
	defer rows.Close()
	for rows.Next() {
		var aid, level, read string
		var at int64
		if rows.Scan(&aid, &at, &level, &read) == nil {
			out[aid] = AlertMark{Since: at, Read: read == "bad" || (read != "" && read == level)}
		}
	}
	return out
}

// ReadAlerts marks active alerts as read. An empty aid = all of them.
func (s *Store) ReadAlerts(user int64, aid string) {
	_, _ = s.DB.Exec("INSERT INTO alertread(user_id, log_id, level) SELECT ?, id, level FROM alertlog WHERE ended=0 AND (?='' OR aid=?) ON CONFLICT(user_id, log_id) DO UPDATE SET level=excluded.level", user, aid, aid)
}

// AlertNames: the rest of the ID of every event with this prefix that was active after since and got as bad as worst.
func (s *Store) AlertNames(prefix, worst string, since int64) []string {
	out := []string{}
	rows, err := s.DB.Query("SELECT aid FROM alertlog WHERE substr(aid,1,?)=? AND worst=? AND (ended=0 OR ended>=?) ORDER BY id", len(prefix), prefix, worst, since)
	if err != nil {
		return out
	}
	defer rows.Close()
	for rows.Next() {
		var aid string
		if rows.Scan(&aid) == nil {
			out = append(out, aid[len(prefix):])
		}
	}
	return out
}

// AlertHistory: newest event first. Always a slice (not nil).
func (s *Store) AlertHistory() []AlertRow { return s.alertHistory("1") }

// AlertHistoryFor is the same for an account that may not see who else signs in: of those events only a new device of its own. Failed attempts are recorded for all
// accounts together, with the name that was tried last, so they are left out.
func (s *Store) AlertHistoryFor(user string) []AlertRow {
	return s.alertHistory("(substr(aid,1,?)<>? OR EXISTS(SELECT 1 FROM login_new n WHERE n.usr=? AND aid=?||n.id))", len(LoginAlert), LoginAlert, user, LoginNewAlert)
}

func (s *Store) alertHistory(where string, args ...any) []AlertRow {
	out := []AlertRow{}
	rows, err := s.DB.Query("SELECT id, worst, body, at, ended FROM alertlog WHERE "+where+" ORDER BY at DESC, id DESC LIMIT ?", append(args, AlertHistMax)...)
	if err != nil {
		return out
	}
	defer rows.Close()
	for rows.Next() {
		var r AlertRow
		var body string
		if rows.Scan(&r.ID, &r.Level, &body, &r.At, &r.Ended) == nil && json.Valid([]byte(body)) {
			r.Body = json.RawMessage(body)
			out = append(out, r)
		}
	}
	return out
}

// ClearAlertHistory deletes events that have ended; the ones still active are never deleted.
func (s *Store) ClearAlertHistory() int64 {
	r, err := s.DB.Exec("DELETE FROM alertlog WHERE ended>0")
	if err != nil {
		return 0
	}
	n, _ := r.RowsAffected()
	return n
}
