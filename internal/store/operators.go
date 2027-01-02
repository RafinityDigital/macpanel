package store

import (
	"database/sql"
	"errors"
	"slices"
	"strings"
)

// Which sites and databases an account with a role of its own (roles.go) may manage. Chosen by an admin, never read from the site itself: its .env could name the database of another project.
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

var ErrNoAccount = errors.New("akun tidak ada")

// SetRoleAccess gives an account another role and, when that is one that an admin made, what it may manage. Its sessions end, so that it takes effect right away.
func (s *Store) SetRoleAccess(name string, role RoleRef, ac Access) error {
	return s.inTx(func(tx *sql.Tx) error {
		var uid int64
		if err := tx.QueryRow("SELECT id FROM users WHERE name=?", name).Scan(&uid); errors.Is(err, sql.ErrNoRows) {
			return ErrNoAccount
		} else if err != nil {
			return err
		}
		if err := giveRole(tx, uid, role, ac); err != nil {
			return err
		}
		_, err := tx.Exec("DELETE FROM sessions WHERE user_id=?", uid)
		return err
	})
}

// giveRole: the role is looked at in the transaction that gives it, so it cannot be deleted in between. One that is off only stays with an account that has it.
func giveRole(tx *sql.Tx, uid int64, role RoleRef, ac Access) error {
	switch role.Kind {
	case RoleAdmin, RoleViewer:
		role.ID, ac = 0, Access{}
	case RoleOperator:
		all, err := rolesIn(tx)
		if err != nil {
			return err
		}
		r := findRole(all, role.ID)
		if r == nil {
			return ErrRoleGone
		}
		var has int
		if err := tx.QueryRow("SELECT COUNT(*) FROM users WHERE id=? AND role=? AND role_id=?", uid, RoleOperator, role.ID).Scan(&has); err != nil {
			return err
		}
		if !r.On && has == 0 {
			return ErrRoleOff
		}
	default:
		return ErrRoleGone
	}
	if _, err := tx.Exec("UPDATE users SET role=?, role_id=? WHERE id=?", role.Kind, role.ID, uid); err != nil {
		return err
	}
	if _, err := tx.Exec("DELETE FROM operator_access WHERE user_id=?", uid); err != nil {
		return err
	}
	for kind, names := range map[string][]string{accessSite: ac.Sites, accessDB: ac.DBs} {
		for _, n := range names {
			if _, err := tx.Exec("INSERT OR IGNORE INTO operator_access(user_id,kind,name) VALUES(?,?,?)", uid, kind, n); err != nil {
				return err
			}
		}
	}
	return nil
}

// ForgetSiteAccess and ForgetDBAccess: a new site or database with the name of one that was removed must not fall to the operator of the old one.
func (s *Store) ForgetSiteAccess(name string) {
	_, _ = s.DB.Exec("DELETE FROM operator_access WHERE kind=? AND name=?", accessSite, name)
}

func (s *Store) ForgetDBAccess(engine, name string) {
	_, _ = s.DB.Exec("DELETE FROM operator_access WHERE kind=? AND name=?", accessDB, strings.Join([]string{engine, name}, "/"))
}
