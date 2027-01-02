package store

import (
	"database/sql"
	"errors"
	"fmt"
	"log"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/crypto"
)

func auditHash(prev string, at int64, usr, action, detail, ip string) string {
	return crypto.Sha256hex(fmt.Sprintf("%s|%d|%s|%s|%s|%s", prev, at, usr, action, detail, ip))
}

func Clean(s string, n int) string {
	var b strings.Builder
	for _, r := range s {
		if r >= 32 && r != 127 {
			b.WriteRune(r)
		}
	}
	o := b.String()
	if len(o) > n {
		o = o[:n]
	}
	return o
}

func (s *Store) Audit(usr, action, detail, ip string, now time.Time) {
	tx, err := s.DB.Begin()
	if err != nil {
		return
	}
	defer tx.Rollback()
	var prev string
	if err := tx.QueryRow("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").Scan(&prev); err != nil && !errors.Is(err, sql.ErrNoRows) {
		return
	}
	usr, action, detail, ip = Clean(usr, 40), Clean(action, 40), Clean(detail, 200), Clean(ip, 45)
	at := now.Unix()
	if _, err := tx.Exec("INSERT INTO audit(at,usr,action,detail,ip,prev,hash) VALUES(?,?,?,?,?,?,?)", at, usr, action, detail, ip, prev, auditHash(prev, at, usr, action, detail, ip)); err != nil {
		log.Printf("audit gagal ditulis: %v", err)
		return
	}
	if err := tx.Commit(); err != nil {
		log.Printf("audit gagal di-commit: %v", err)
	}
}

// VerifyAudit checks the chain; it returns the number of valid rows, and an error when something was changed/deleted.
func (s *Store) VerifyAudit() (int, error) {
	anchor := s.Setting(auditAnchorKey, "") // read before the query is opened: there is only one database connection
	rows, err := s.DB.Query("SELECT id,at,usr,action,detail,ip,prev,hash FROM audit ORDER BY id")
	if err != nil {
		return 0, err
	}
	defer rows.Close()
	prev, n := anchor, 0
	for rows.Next() {
		var id, at int64
		var usr, action, detail, ip, p, h string
		if rows.Scan(&id, &at, &usr, &action, &detail, &ip, &p, &h) != nil {
			continue
		}
		if p != prev || h != auditHash(p, at, usr, action, detail, ip) {
			return n, fmt.Errorf("rantai audit rusak di baris id=%d", id)
		}
		prev = h
		n++
	}
	return n, nil
}

type AuditRow struct {
	ID     int64  `json:"id"`
	At     int64  `json:"at"`
	User   string `json:"user"`
	Action string `json:"action"`
	Detail string `json:"detail"`
	IP     string `json:"ip"`
}

// RecentAudit returns the newest n rows (used by the tests and the overview).
func (s *Store) RecentAudit(n int) []AuditRow {
	pg, _ := s.AuditPage(PageReq{Limit: n})
	return pg.Rows
}

// AuditPage: a page of the audit log, newest first. Q searches in user, action, detail and IP.
func (s *Store) AuditPage(p PageReq) (Page[AuditRow], error) { return s.auditPage(p) }

// AuditPageFor is the same for an account that may not see who else signs in. Left out in the query, so that the total and the pages are right.
func (s *Store) AuditPageFor(user string, p PageReq) (Page[AuditRow], error) {
	p.only, p.onlyArgs = withoutOthersLogins(user)
	return s.auditPage(p)
}

func (s *Store) auditPage(p PageReq) (Page[AuditRow], error) {
	return paged(s, "audit", "id,at,usr,action,detail,ip", []string{"usr", "action", "detail", "ip"}, p,
		func(r interface{ Scan(...any) error }) (AuditRow, int64, error) {
			var a AuditRow
			err := r.Scan(&a.ID, &a.At, &a.User, &a.Action, &a.Detail, &a.IP)
			return a, a.ID, err
		})
}

const auditAnchorKey = "audit_anchor"

// PruneAudit drops audit rows older than before, but always keeps the newest keepMin rows. The hash chain can still be verified: the hash of the last dropped
// row is saved as the anchor (audit_anchor) in the same transaction, and VerifyAudit starts from that anchor. Returns the number of dropped rows.
func (s *Store) PruneAudit(before int64, keepMin int) (int64, error) {
	if keepMin < 1 {
		keepMin = 1
	}
	tx, err := s.DB.Begin()
	if err != nil {
		return 0, err
	}
	defer func() { _ = tx.Rollback() }()
	var cut sql.NullInt64
	// candidates: older than before AND outside the newest keepMin rows; cut = the largest candidate id (a contiguous prefix)
	if err := tx.QueryRow(`SELECT MAX(id) FROM audit WHERE at<? AND id NOT IN (SELECT id FROM audit ORDER BY id DESC LIMIT ?)`, before, keepMin).Scan(&cut); err != nil {
		return 0, err
	}
	if !cut.Valid {
		return 0, nil
	}
	var anchor string
	if err := tx.QueryRow("SELECT hash FROM audit WHERE id=?", cut.Int64).Scan(&anchor); err != nil {
		return 0, err
	}
	if _, err := tx.Exec("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", auditAnchorKey, anchor); err != nil {
		return 0, err
	}
	r, err := tx.Exec("DELETE FROM audit WHERE id<=?", cut.Int64)
	if err != nil {
		return 0, err
	}
	n, _ := r.RowsAffected()
	return n, tx.Commit()
}

// AuditOldest: time of the oldest audit row (0 when empty), for the lower bound of the date picker in the UI.
func (s *Store) AuditOldest() int64 {
	var at sql.NullInt64
	_ = s.DB.QueryRow("SELECT MIN(at) FROM audit").Scan(&at)
	return at.Int64
}
