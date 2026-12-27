package store

import (
	"slices"
	"strings"
)

// What an operator may manage. Chosen by an admin, never read from the site itself: its .env could name the database of another project.
const operatorSchema = `
CREATE TABLE IF NOT EXISTS operator_access(user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, kind TEXT NOT NULL, name TEXT NOT NULL,
  PRIMARY KEY(user_id, kind, name)) WITHOUT ROWID;
`

const (
	RoleAdmin    = "admin"
	RoleViewer   = "viewer"
	RoleOperator = "operator"

	accessSite = "site"
	accessDB   = "db"
)

func ValidRole(r string) bool { return r == RoleAdmin || r == RoleViewer || r == RoleOperator }

// Access: site names, and databases as "engine/name".
type Access struct {
	Sites []string `json:"sites"`
	DBs   []string `json:"dbs"`
}

func (a Access) Site(name string) bool       { return name != "" && slices.Contains(a.Sites, name) }
func (a Access) DB(engine, name string) bool { return slices.Contains(a.DBs, engine+"/"+name) }

// AccessOf: a read that fails gives no access.
func (s *Store) AccessOf(uid int64) Access {
	out := Access{Sites: []string{}, DBs: []string{}}
	err := s.Rows(func(scan func(...any) error) error {
		var kind, name string
		if err := scan(&kind, &name); err != nil {
			return err
		}
		switch kind {
		case accessSite:
			out.Sites = append(out.Sites, name)
		case accessDB:
			out.DBs = append(out.DBs, name)
		}
		return nil
	}, "SELECT kind,name FROM operator_access WHERE user_id=? ORDER BY kind,name", uid)
	if err != nil {
		return Access{Sites: []string{}, DBs: []string{}}
	}
	return out
}

// SetRoleAccess changes the role and, for an operator, what they may manage. Sessions are revoked, so that it takes effect right away.
func (s *Store) SetRoleAccess(name, role string, ac Access) bool {
	if !ValidRole(role) {
		return false
	}
	tx, err := s.DB.Begin()
	if err != nil {
		return false
	}
	defer func() { _ = tx.Rollback() }()
	var uid int64
	if tx.QueryRow("SELECT id FROM users WHERE name=?", name).Scan(&uid) != nil {
		return false
	}
	run := func(q string, args ...any) {
		if err == nil {
			_, err = tx.Exec(q, args...)
		}
	}
	run("UPDATE users SET role=? WHERE id=?", role, uid)
	run("DELETE FROM operator_access WHERE user_id=?", uid)
	if role == RoleOperator {
		for _, n := range ac.Sites {
			run("INSERT OR IGNORE INTO operator_access(user_id,kind,name) VALUES(?,?,?)", uid, accessSite, n)
		}
		for _, n := range ac.DBs {
			run("INSERT OR IGNORE INTO operator_access(user_id,kind,name) VALUES(?,?,?)", uid, accessDB, n)
		}
	}
	run("DELETE FROM sessions WHERE user_id=?", uid)
	return err == nil && tx.Commit() == nil
}

// ForgetSiteAccess and ForgetDBAccess: a new site or database with the name of one that was removed must not fall to the operator of the old one.
func (s *Store) ForgetSiteAccess(name string) {
	_, _ = s.DB.Exec("DELETE FROM operator_access WHERE kind=? AND name=?", accessSite, name)
}

func (s *Store) ForgetDBAccess(engine, name string) {
	_, _ = s.DB.Exec("DELETE FROM operator_access WHERE kind=? AND name=?", accessDB, strings.Join([]string{engine, name}, "/"))
}
