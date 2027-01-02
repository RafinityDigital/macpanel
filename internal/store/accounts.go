package store

import (
	"database/sql"
	"time"
)

type AccountRow struct {
	Name string `json:"name"`
	// Role: admin, viewer, or the id of a role (RoleRef). RoleOn: accounts with it can sign in.
	Role       string `json:"role"`
	RoleName   string `json:"role_name"`
	RoleSeed   string `json:"role_seed"`
	RoleOn     bool   `json:"role_on"`
	Disabled   bool   `json:"disabled"`
	TOTPOn     bool   `json:"totp_on"`
	MustChange bool   `json:"must_change"`
	Created    int64  `json:"created"`
	Self       bool   `json:"self"`
	Display    string `json:"display_name"`
	Avatar     string `json:"avatar"`
	// LastLogin: time of the last successful sign-in (0 = never). Sessions: number of full sessions still alive (not expired and not idle for too long).
	LastLogin int64 `json:"last_login"`
	Sessions  int   `json:"sessions"`
	// Access: the sites and databases that were chosen for it; nil for an admin and a read-only account.
	Access *Access `json:"access,omitempty"`
}

func (s *Store) AccountRows(self string) []AccountRow {
	out := []AccountRow{}
	operators := map[int]int64{}
	now := time.Now().Unix()
	rows, err := s.DB.Query(`SELECT u.id,u.name,u.disabled,u.totp_on,u.must_change,u.created,u.display_name,u.avatar,
	  (SELECT COALESCE(MAX(a.at),0) FROM audit a WHERE a.usr=u.name AND a.action IN ('login_ok','login_trusted','login_ok_no2fa')),
	  (SELECT COUNT(*) FROM sessions x WHERE x.user_id=u.id AND x.stage='full' AND x.expires>? AND x.last_seen>?),`+roleCols+`
	  FROM users u`+roleJoin+`ORDER BY u.name`, now, now-int64(s.IdleTTL().Seconds()))
	if err != nil {
		return out
	}
	defer rows.Close()
	for rows.Next() {
		var r AccountRow
		var d, t, m int
		var id int64
		var h heldRole
		if rows.Scan(append([]any{&id, &r.Name, &d, &t, &m, &r.Created, &r.Display, &r.Avatar, &r.LastLogin, &r.Sessions}, h.dest()...)...) != nil {
			continue
		}
		_, on := h.open()
		r.Role, r.RoleOn = h.ref.String(), on
		r.Disabled, r.TOTPOn, r.MustChange, r.Self = d == 1, t == 1, m == 1, r.Name == self
		if h.ref.Kind == RoleOperator {
			r.RoleName, r.RoleSeed = h.name, h.seed
			operators[len(out)] = id
		}
		out = append(out, r)
	}
	_ = rows.Close() // before the next query: a store in a test has one connection
	for i, id := range operators {
		ac := s.AccessOf(id)
		out[i].Access = &ac
	}
	return out
}

// NewAccount is an account that an admin makes. Its password is a temporary one.
type NewAccount struct {
	Name, Display, PassHash string
	TOTPEnc                 []byte
	Role                    RoleRef
	Access                  Access
}

// AddAccount makes the account together with its role: one without the other never exists.
func (s *Store) AddAccount(n NewAccount, now int64) error {
	return s.inTx(func(tx *sql.Tx) error {
		r, err := tx.Exec("INSERT INTO users(name,display_name,pass_hash,totp_enc,created,role,totp_on,must_change) VALUES(?,?,?,?,?,?,0,1)", n.Name, n.Display, n.PassHash, n.TOTPEnc, now, RoleViewer)
		if err != nil {
			return err
		}
		uid, err := r.LastInsertId()
		if err != nil {
			return err
		}
		return giveRole(tx, uid, n.Role, n.Access)
	})
}

// CreateAccount makes an account with a role as it is stored, without looking at it. An operator that is made this way has no role yet, as in an older panel.
func (s *Store) CreateAccount(name, passHash string, totpEnc []byte, role string, now int64) bool {
	_, err := s.DB.Exec("INSERT INTO users(name,pass_hash,totp_enc,created,role,totp_on,must_change) VALUES(?,?,?,?,?,0,1)", name, passHash, totpEnc, now, role)
	return err == nil
}

// SetTempPassword: a temporary password from the admin; it must be changed at sign-in. All sessions, trusted devices and tokens are revoked.
func (s *Store) SetTempPassword(uid int64, hash string) error {
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer tx.Rollback()
	if _, err := tx.Exec("UPDATE users SET pass_hash=?, must_change=1 WHERE id=?", hash, uid); err != nil {
		return err
	}
	for _, q := range []string{"DELETE FROM sessions WHERE user_id=?", "DELETE FROM trusted WHERE user_id=?", "DELETE FROM tokens WHERE user_id=?"} {
		if _, err := tx.Exec(q, uid); err != nil {
			return err
		}
	}
	if err := unlock(tx, uid); err != nil {
		return err
	}
	return tx.Commit()
}

// unlock clears the count of failed attempts of one account; called when its password is changed, so that an owner who is locked out (also by someone else's
// guesses) can sign in right away. The counts per IP are cleared as well, because it is not known which IP is the owner's.
func unlock(tx *sql.Tx, uid int64) error {
	var name string
	if err := tx.QueryRow("SELECT name FROM users WHERE id=?", uid).Scan(&name); err != nil {
		return err
	}
	perIP := "u:" + name + "|"
	_, err := tx.Exec("DELETE FROM attempts WHERE k IN (?,?,?) OR substr(k,1,?)=? OR substr(k,1,3)='ip:'",
		"ua:"+name, "t:"+name, "s:"+name, len(perIP), perIP)
	return err
}

func (s *Store) SetDisabled(name string, off bool) bool {
	v := 0
	if off {
		v = 1
	}
	r, err := s.DB.Exec("UPDATE users SET disabled=? WHERE name=?", v, name)
	if err != nil {
		return false
	}
	n, _ := r.RowsAffected()
	if n == 1 && off {
		_, _ = s.DB.Exec("DELETE FROM sessions WHERE user_id=(SELECT id FROM users WHERE name=?)", name)
		_, _ = s.DB.Exec("DELETE FROM trusted WHERE user_id=(SELECT id FROM users WHERE name=?)", name)
	}
	return n == 1
}

func (s *Store) AdminsExcept(name string) int {
	var n int
	_ = s.DB.QueryRow("SELECT COUNT(*) FROM users WHERE role='admin' AND disabled=0 AND name<>?", name).Scan(&n) // read failure = n 0 = treated as no other admin (safe: the guard refuses)
	return n
}

func (s *Store) CreateUser(name, passHash string, totpEnc []byte, recoveryHashes []string) error {
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer tx.Rollback()
	res, err := tx.Exec("INSERT INTO users(name,pass_hash,totp_enc,created) VALUES(?,?,?,?)", name, passHash, totpEnc, time.Now().Unix())
	if err != nil {
		return err
	}
	id, _ := res.LastInsertId()
	for _, h := range recoveryHashes {
		if _, err := tx.Exec("INSERT INTO recovery(user_id,hash) VALUES(?,?)", id, h); err != nil {
			return err
		}
	}
	return tx.Commit()
}

func (s *Store) GetUser(name string) *User {
	u := &User{}
	var dis, on, mc int
	var h heldRole
	err := s.DB.QueryRow("SELECT u.id,u.name,u.pass_hash,u.totp_enc,u.totp_last,u.disabled,u.totp_on,u.must_change,"+roleCols+" FROM users u"+roleJoin+"WHERE u.name=?", name).
		Scan(append([]any{&u.ID, &u.Name, &u.PassHash, &u.TOTPEnc, &u.TOTPLast, &dis, &on, &mc}, h.dest()...)...)
	if err != nil {
		return nil
	}
	_, open := h.open()
	u.Disabled = dis == 1 || !open
	u.TOTPOn = on == 1
	u.MustChange = mc == 1
	return u
}

type UserRow struct {
	Name     string
	Role     RoleRef
	Disabled bool
	Created  int64
}

func (s *Store) UserRows() []UserRow {
	rows, err := s.DB.Query("SELECT name,role,role_id,disabled,created FROM users ORDER BY name")
	if err != nil {
		return nil
	}
	defer rows.Close()
	out := []UserRow{}
	for rows.Next() {
		var u UserRow
		var dis int
		if rows.Scan(&u.Name, &u.Role.Kind, &u.Role.ID, &dis, &u.Created) != nil {
			continue
		}
		u.Disabled = dis == 1
		out = append(out, u)
	}
	return out
}

// SetRole makes the account an admin or a read-only one, and ends its sessions so that this takes effect right away.
func (s *Store) SetRole(name, kind string) bool {
	return s.SetRoleAccess(name, RoleRef{Kind: kind}, Access{}) == nil
}

func (s *Store) ListUsers() []string {
	rows, err := s.DB.Query("SELECT name FROM users ORDER BY name")
	if err != nil {
		return nil
	}
	defer rows.Close()
	var out []string
	for rows.Next() {
		var n string
		if rows.Scan(&n) != nil {
			continue
		}
		out = append(out, n)
	}
	return out
}

// DeleteUser deletes a user with their sessions and recovery codes (cascade). Returns false when there is no such user.
func (s *Store) DeleteUser(name string) bool {
	r, err := s.DB.Exec("DELETE FROM users WHERE name=?", name)
	if err != nil {
		return false
	}
	n, _ := r.RowsAffected()
	return n == 1
}

// SetPassword replaces the password hash and revokes all sessions of the user except the one in use.
func (s *Store) SetPassword(uid int64, hash, keepSession string) error {
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer tx.Rollback()
	if _, err := tx.Exec("UPDATE users SET pass_hash=?, must_change=0 WHERE id=?", hash, uid); err != nil {
		return err
	}
	if _, err := tx.Exec("DELETE FROM sessions WHERE user_id=? AND id<>?", uid, keepSession); err != nil {
		return err
	}
	if _, err := tx.Exec("DELETE FROM trusted WHERE user_id=?", uid); err != nil {
		return err
	}
	if err := unlock(tx, uid); err != nil {
		return err
	}
	return tx.Commit()
}

// RenameUser changes the sign-in name. The password, 2FA, recovery codes and trusted devices stay; active sessions are revoked.
func (s *Store) RenameUser(oldName, newName string) bool {
	tx, err := s.DB.Begin()
	if err != nil {
		return false
	}
	defer tx.Rollback()
	var uid int64
	if tx.QueryRow("SELECT id FROM users WHERE name=?", oldName).Scan(&uid) != nil {
		return false
	}
	if _, err := tx.Exec("UPDATE users SET name=? WHERE id=?", newName, uid); err != nil {
		return false
	}
	if _, err := tx.Exec("DELETE FROM sessions WHERE user_id=?", uid); err != nil {
		return false
	}
	return tx.Commit() == nil
}

// Profile: display name and avatar (empty = the initials of the name).
func (s *Store) Profile(name string) (display, avatar string) {
	_ = s.DB.QueryRow("SELECT display_name,avatar FROM users WHERE name=?", name).Scan(&display, &avatar)
	return
}

func (s *Store) SetProfile(name, display, avatar string) bool {
	r, err := s.DB.Exec("UPDATE users SET display_name=?, avatar=? WHERE name=?", display, avatar, name)
	if err != nil {
		return false
	}
	n, _ := r.RowsAffected()
	return n == 1
}

// Lang: the language code the account chose ("" = follow the browser). Validated in the handler against the list of known codes.
func (s *Store) Lang(name string) (l string) {
	_ = s.DB.QueryRow("SELECT lang FROM users WHERE name=?", name).Scan(&l)
	return
}

func (s *Store) SetLang(name, lang string) bool {
	r, err := s.DB.Exec("UPDATE users SET lang=? WHERE name=?", lang, name)
	if err != nil {
		return false
	}
	n, _ := r.RowsAffected()
	return n == 1
}
