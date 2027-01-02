package store

import (
	"database/sql"
	"encoding/json"
	"errors"
	"slices"
	"strconv"
	"strings"
)

// Roles that an admin makes: a name and a set of rights. Every account with one is stored as an operator (users.role) together with the id of its role
// (users.role_id): an older panel does not know the second column, and would treat a role that it does not know almost like an admin. An id is never used again.
// rights is a JSON list; what cannot be read there closes the role.
const roleSchema = `
CREATE TABLE IF NOT EXISTS roles(id INTEGER PRIMARY KEY AUTOINCREMENT, seed TEXT NOT NULL DEFAULT '', name TEXT NOT NULL DEFAULT '', descr TEXT NOT NULL DEFAULT '',
  disabled INTEGER NOT NULL DEFAULT 0, rights TEXT NOT NULL, created INTEGER NOT NULL);
`

// Right is one thing that a role allows. A new one is off for every role that is there already, because their lists do not have it.
type Right string

const (
	RightView     Right = "view"
	RightDeploy   Right = "deploy"
	RightConfig   Right = "config"
	RightEnv      Right = "env"
	RightCopies   Right = "copies"
	RightHook     Right = "hook"
	RightQueue    Right = "queue"
	RightDBBackup Right = "dbBackup"
	RightDBUsers  Right = "dbUsers"
	RightLogins   Right = "logins"
)

// AllRights: the only list of them. cmd/genapi makes the type of the UI from it.
var AllRights = []Right{RightView, RightDeploy, RightConfig, RightEnv, RightCopies, RightHook, RightQueue, RightDBBackup, RightDBUsers, RightLogins}

// rightNeeds: what a right cannot do without. Everything about a site is opened from its page, and a webhook starts a deploy at every push.
var rightNeeds = map[Right]Right{RightDeploy: RightView, RightConfig: RightView, RightEnv: RightView, RightCopies: RightView, RightQueue: RightView, RightHook: RightDeploy}

// Given: what a choice of rights really gives. One that is not known, or whose condition is off, is off.
func Given(picked []Right) []Right {
	var holds func(Right) bool
	holds = func(r Right) bool {
		need, has := rightNeeds[r]
		return slices.Contains(picked, r) && (!has || holds(need))
	}
	out := []Right{}
	for _, r := range AllRights {
		if holds(r) {
			out = append(out, r)
		}
	}
	return out
}

// readRights reads the column. false: nothing in it gives a right, so nobody signs in with this role.
func readRights(raw string) ([]Right, bool) {
	var picked []Right
	if json.Unmarshal([]byte(raw), &picked) != nil {
		return []Right{}, false
	}
	rights := Given(picked)
	return rights, len(rights) > 0
}

// RoleRef says which role: RoleAdmin, RoleViewer, or RoleOperator with the id of one that an admin made.
type RoleRef struct {
	Kind string
	ID   int64
}

// ParseRole reads the id of a role as the API writes it: admin, viewer, or r<number>.
func ParseRole(s string) (RoleRef, bool) {
	if s == RoleAdmin || s == RoleViewer {
		return RoleRef{Kind: s}, true
	}
	n, err := strconv.ParseInt(strings.TrimPrefix(s, "r"), 10, 64)
	ref := RoleRef{Kind: RoleOperator, ID: n}
	return ref, err == nil && n > 0 && ref.String() == s
}

func (r RoleRef) String() string {
	if r.Kind != RoleOperator {
		return r.Kind
	}
	return "r" + strconv.FormatInt(r.ID, 10)
}

// The two examples that every panel starts with. Their name and description are empty until somebody changes them, so that they follow the language of the reader.
const (
	SeedManager = "manager"
	SeedDeploy  = "deploy"

	kRolesSeeded = "roles_seeded"
)

// seedNames: how an example is shown, in Indonesian and in English (the UI has the same words).
var seedNames = map[string][2]string{SeedManager: {"Pengelola", "Manager"}, SeedDeploy: {"Deploy", "Deploy"}}

// builtinNames cannot be the name of another role: what the two fixed ones are called, and what accounts with a role were called before 1.18.
var builtinNames = []string{"Admin", "Hanya-baca", "Read-only", "Viewer", "Operator"}

// managerRights is exactly what an operator could do in 1.17.1 (TestOldOperatorsKeepExactlyWhatTheyCouldDo).
var managerRights = []Right{RightView, RightDeploy, RightConfig, RightEnv, RightCopies, RightHook, RightDBBackup, RightDBUsers}

// Role is one that an admin made, or an example.
type Role struct {
	ID         int64
	Seed       string
	Name, Desc string // both empty: an example that was not changed yet
	On         bool   // accounts with it can sign in
	Rights     []Right
}

func (r Role) Ref() RoleRef { return RoleRef{Kind: RoleOperator, ID: r.ID} }

// Titles: every name under which it is shown, Indonesian first.
func (r Role) Titles() []string {
	if seed, ok := seedNames[r.Seed]; ok && r.Name == "" {
		return seed[:]
	}
	return []string{r.Name}
}

// MaxRoles keeps the list readable; nobody needs more.
const MaxRoles = 50

var (
	ErrRoleGone  = errors.New("peran tidak ditemukan")
	ErrRoleOff   = errors.New("peran itu nonaktif. Aktifkan dulu, atau pilih peran lain")
	ErrRoleUsed  = errors.New("peran ini masih dipakai. Pindahkan dulu akunnya ke peran lain")
	ErrRoleName  = errors.New("nama peran itu sudah dipakai atau dicadangkan")
	ErrRoleEmpty = errors.New("nama peran wajib diisi, 1-32 karakter")
	ErrRoleMany  = errors.New("paling banyak 50 peran")
)

type query interface {
	Query(string, ...any) (*sql.Rows, error)
}

func rolesIn(q query) ([]Role, error) {
	rows, err := q.Query("SELECT id,seed,name,descr,disabled,rights FROM roles ORDER BY id")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Role{}
	for rows.Next() {
		var r Role
		var off int
		var raw string
		if err := rows.Scan(&r.ID, &r.Seed, &r.Name, &r.Desc, &off, &raw); err != nil {
			return nil, err
		}
		rights, ok := readRights(raw)
		r.Rights, r.On = rights, ok && off == 0
		out = append(out, r)
	}
	return out, rows.Err()
}

// Roles: the ones that an admin made and the examples, oldest first.
func (s *Store) Roles() ([]Role, error) { return rolesIn(s.DB) }

// RoleOf: one of them; nil when it is not there or cannot be read.
func (s *Store) RoleOf(id int64) *Role {
	all, err := s.Roles()
	if err != nil {
		return nil
	}
	return findRole(all, id)
}

func findRole(all []Role, id int64) *Role {
	if i := slices.IndexFunc(all, func(r Role) bool { return r.ID == id }); i >= 0 {
		return &all[i]
	}
	return nil
}

type RoleUser struct {
	Name    string `json:"name"`
	Display string `json:"display_name"`
}

// RoleUsers: who has which role.
func (s *Store) RoleUsers() (map[RoleRef][]RoleUser, error) {
	out := map[RoleRef][]RoleUser{}
	err := s.Rows(func(scan func(...any) error) error {
		var ref RoleRef
		var u RoleUser
		if err := scan(&ref.Kind, &ref.ID, &u.Name, &u.Display); err != nil {
			return err
		}
		if ref.Kind != RoleOperator { // the id of an earlier role can still be there
			ref.ID = 0
		}
		out[ref] = append(out[ref], u)
		return nil
	}, "SELECT role,role_id,name,display_name FROM users ORDER BY name")
	return out, err
}

// inTx runs fn in a transaction that has the lock for writing from the start, so that what fn reads is still true when it writes: two requests, or a command in
// Terminal, take their turn.
func (s *Store) inTx(fn func(*sql.Tx) error) error { return lockedTx(s.DB, fn) }

func lockedTx(db *sql.DB, fn func(*sql.Tx) error) error {
	tx, err := db.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	if _, err := tx.Exec("DELETE FROM roles WHERE id<0"); err != nil { // matches nothing; a transaction takes the lock at its first write
		return err
	}
	if err := fn(tx); err != nil {
		return err
	}
	return tx.Commit()
}

// nameFree: no other role is shown under this name, whatever the language and the capitals.
func nameFree(all []Role, name string, self int64) bool {
	same := func(x string) bool { return strings.EqualFold(x, name) }
	if slices.ContainsFunc(builtinNames, same) {
		return false
	}
	return !slices.ContainsFunc(all, func(r Role) bool { return r.ID != self && slices.ContainsFunc(r.Titles(), same) })
}

func writeRights(rights []Right) string {
	b, _ := json.Marshal(Given(rights)) // strings always fit
	return string(b)
}

// AddRole makes a role. The name was tidied and checked by the caller, except for being free.
func (s *Store) AddRole(name, desc string, rights []Right, now int64) (id int64, err error) {
	if name == "" {
		return 0, ErrRoleEmpty
	}
	err = s.inTx(func(tx *sql.Tx) error {
		all, err := rolesIn(tx)
		if err != nil {
			return err
		}
		if len(all) >= MaxRoles {
			return ErrRoleMany
		}
		if !nameFree(all, name, 0) {
			return ErrRoleName
		}
		r, err := tx.Exec("INSERT INTO roles(name,descr,rights,created) VALUES(?,?,?,?)", name, desc, writeRights(rights), now)
		if err != nil {
			return err
		}
		id, err = r.LastInsertId()
		return err
	})
	return id, err
}

// SaveRole changes a role. Other rights end the sessions of everybody who has it; another name or description does not. An empty name is only for an example that
// still has none.
func (s *Store) SaveRole(id int64, name, desc string, rights []Right) (ended bool, err error) {
	err = s.inTx(func(tx *sql.Tx) error {
		all, err := rolesIn(tx)
		if err != nil {
			return err
		}
		was := findRole(all, id)
		switch {
		case was == nil:
			return ErrRoleGone
		case name == "" && (was.Name != "" || seedNames[was.Seed][0] == ""):
			return ErrRoleEmpty
		case name != was.Name && !nameFree(all, name, id):
			return ErrRoleName
		}
		if _, err := tx.Exec("UPDATE roles SET name=?, descr=?, rights=? WHERE id=?", name, desc, writeRights(rights), id); err != nil {
			return err
		}
		if ended = !slices.Equal(was.Rights, Given(rights)); !ended {
			return nil
		}
		return endRoleSessions(tx, id)
	})
	return ended && err == nil, err
}

// SetRoleOn turns a role on or off. Nobody signs in with one that is off, and whoever is signed in with it is out.
func (s *Store) SetRoleOn(id int64, on bool) error {
	off := 1
	if on {
		off = 0
	}
	return s.inTx(func(tx *sql.Tx) error {
		if err := oneRole(tx.Exec("UPDATE roles SET disabled=? WHERE id=?", off, id)); err != nil || on {
			return err
		}
		return endRoleSessions(tx, id)
	})
}

// oneRole: the change was made to a role that is there.
func oneRole(r sql.Result, err error) error {
	if err != nil {
		return err
	}
	if n, err := r.RowsAffected(); err != nil || n == 1 {
		return err
	}
	return ErrRoleGone
}

func endRoleSessions(tx *sql.Tx, id int64) error {
	_, err := tx.Exec("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE role=? AND role_id=?)", RoleOperator, id)
	return err
}

// RemoveRole deletes a role that no account has. Whether one has it is looked at in the same transaction, so nobody can be given the role in between.
func (s *Store) RemoveRole(id int64) error {
	return s.inTx(func(tx *sql.Tx) error {
		var used int
		if err := tx.QueryRow("SELECT COUNT(*) FROM users WHERE role=? AND role_id=?", RoleOperator, id).Scan(&used); err != nil {
			return err
		}
		if used > 0 {
			return ErrRoleUsed
		}
		return oneRole(tx.Exec("DELETE FROM roles WHERE id=?", id))
	})
}

// startRoles runs when the database is opened. The examples are made once, so that one that was deleted stays away. An operator without a role comes from an older
// panel, at the update or after going back to one for a while: they get the example that allows what an operator could do, with the same sites and databases.
func startRoles(db *sql.DB, now int64) error {
	var todo bool
	if err := db.QueryRow(`SELECT NOT EXISTS(SELECT 1 FROM settings WHERE k=?) OR EXISTS(SELECT 1 FROM users WHERE role=? AND role_id=0 OR role<>? AND role_id<>0)`,
		kRolesSeeded, RoleOperator, RoleOperator).Scan(&todo); err != nil || !todo {
		return err
	}
	return lockedTx(db, func(tx *sql.Tx) error {
		add := func(seed, name string, rights []Right) error {
			_, err := tx.Exec("INSERT INTO roles(seed,name,rights,created) VALUES(?,?,?,?)", seed, name, writeRights(rights), now)
			return err
		}
		first, err := tx.Exec("INSERT OR IGNORE INTO settings(k,v) VALUES(?,'1')", kRolesSeeded)
		if err != nil {
			return err
		}
		if n, err := first.RowsAffected(); err != nil {
			return err
		} else if n == 1 {
			if err := errors.Join(add(SeedManager, "", managerRights), add(SeedDeploy, "", []Right{RightView, RightDeploy})); err != nil {
				return err
			}
		}
		if _, err := tx.Exec("UPDATE users SET role_id=0 WHERE role<>?", RoleOperator); err != nil {
			return err
		}
		var waiting int
		if err := tx.QueryRow("SELECT COUNT(*) FROM users WHERE role=? AND role_id=0", RoleOperator).Scan(&waiting); err != nil || waiting == 0 {
			return err
		}
		all, err := rolesIn(tx)
		if err != nil {
			return err
		}
		if !slices.ContainsFunc(all, func(r Role) bool { return r.Seed == SeedManager }) { // it was deleted
			name := ""
			if !nameFree(all, seedNames[SeedManager][0], 0) || !nameFree(all, seedNames[SeedManager][1], 0) {
				name = "Operator" // somebody took the name since; nobody can take this one
			}
			if err := add(SeedManager, name, managerRights); err != nil {
				return err
			}
		}
		_, err = tx.Exec("UPDATE users SET role_id=(SELECT MIN(id) FROM roles WHERE seed=?) WHERE role=? AND role_id=0", SeedManager, RoleOperator)
		return err
	})
}

// roleJoin and roleCols read the role of an account next to the account itself (users u), for heldRole.
const (
	roleJoin = " LEFT JOIN roles r ON r.id=u.role_id AND u.role='" + RoleOperator + "' "
	roleCols = "u.role,u.role_id,COALESCE(r.seed,''),COALESCE(r.name,''),COALESCE(r.disabled,1),COALESCE(r.rights,'')"
)

// heldRole is the role of an account as the database has it.
type heldRole struct {
	ref        RoleRef
	seed, name string
	off        int
	raw        string
}

func (h *heldRole) dest() []any {
	return []any{&h.ref.Kind, &h.ref.ID, &h.seed, &h.name, &h.off, &h.raw}
}

// open: whether an account with this role can be used, and what the role allows. Everything that is not plainly right is a no: a role that is gone, off, or cannot be
// read, and a kind of account that this version does not know.
func (h *heldRole) open() ([]Right, bool) {
	switch h.ref.Kind {
	case RoleAdmin, RoleViewer:
		return FixedRights(h.ref.Kind), true
	case RoleOperator:
		if h.off != 0 {
			return nil, false
		}
		return readRights(h.raw)
	}
	return nil, false
}

// FixedRights: what the two fixed roles are said to have. It decides nothing: they are not held to rights (Session.Can).
func FixedRights(kind string) []Right {
	if kind == RoleAdmin {
		return slices.Clone(AllRights)
	}
	return []Right{RightView}
}
