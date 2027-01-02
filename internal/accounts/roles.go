package accounts

import (
	"errors"
	"net/http"
	"slices"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Roles: what an account with one may do is decided in core/operator.go, by the rights that are stored here. Which sites and databases is chosen per account.

const (
	maxRoleName = 32
	maxRoleDesc = 200
)

type roleRow struct {
	ID     string           `json:"id"`
	Seed   string           `json:"seed"` // an example; while its name is empty, the UI gives it one in the language of the reader
	Name   string           `json:"name"`
	Desc   string           `json:"desc"`
	On     bool             `json:"on"`    // accounts with it can sign in
	Fixed  bool             `json:"fixed"` // built in, cannot be changed
	Rights []store.Right    `json:"rights"`
	Users  []store.RoleUser `json:"users"`
}

// Roles: GET /api/roles. The two fixed ones come first.
func Roles(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	made, err := a.Store.Roles()
	users, err2 := a.Store.RoleUsers()
	if errors.Join(err, err2) != nil {
		core.WriteError(w, 500, "gagal membaca peran")
		return
	}
	rows := []roleRow{}
	add := func(ref store.RoleRef, x roleRow) {
		x.ID, x.Users = ref.String(), append([]store.RoleUser{}, users[ref]...)
		rows = append(rows, x)
	}
	for _, kind := range []string{store.RoleAdmin, store.RoleViewer} {
		add(store.RoleRef{Kind: kind}, roleRow{On: true, Fixed: true, Rights: store.FixedRights(kind)})
	}
	for _, x := range made {
		add(x.Ref(), roleRow{Seed: x.Seed, Name: x.Name, Desc: x.Desc, On: x.On, Rights: x.Rights})
	}
	core.WriteJSON(w, 200, map[string]any{"roles": rows})
}

// hidden: a character that cannot be seen. In a name it would make two roles look the same.
func hidden(r rune) bool { return unicode.IsControl(r) || unicode.Is(unicode.Cf, r) }

// roleInput reads {name, desc, rights}. An empty name is let through: the store knows for which role that is right.
func roleInput(w http.ResponseWriter, r *http.Request) (name, desc string, rights []store.Right, ok bool) {
	var in struct {
		Name, Desc string
		Rights     []string
	}
	if !core.DecodeJSON(w, r, &in) {
		return "", "", nil, false
	}
	name, desc = strings.TrimSpace(in.Name), strings.TrimSpace(in.Desc)
	if strings.ContainsFunc(name, hidden) || strings.ContainsFunc(desc, unicode.IsControl) {
		core.WriteError(w, 400, "nama dan keterangan peran tidak boleh berisi karakter kontrol")
		return "", "", nil, false
	}
	name = strings.Join(strings.Fields(name), " ")
	if utf8.RuneCountInString(name) > maxRoleName {
		core.WriteError(w, 400, store.ErrRoleEmpty.Error())
		return "", "", nil, false
	}
	if utf8.RuneCountInString(desc) > maxRoleDesc {
		core.WriteError(w, 400, "keterangan peran paling banyak 200 karakter")
		return "", "", nil, false
	}
	for _, x := range in.Rights {
		if !slices.Contains(store.AllRights, store.Right(x)) {
			core.WriteError(w, 400, "hak tidak dikenal: "+store.Clean(x, 40))
			return "", "", nil, false
		}
		rights = append(rights, store.Right(x))
	}
	if rights = store.Given(rights); len(rights) == 0 { // also when only rights were sent that need another one
		core.WriteError(w, 400, "pilih minimal satu hak untuk peran ini")
		return "", "", nil, false
	}
	return name, desc, rights, true
}

// roleFailed answers what the store refused.
func roleFailed(w http.ResponseWriter, err error) {
	code := 500
	switch {
	case errors.Is(err, store.ErrRoleEmpty):
		code = 400
	case errors.Is(err, store.ErrRoleGone):
		code = 404
	case errors.Is(err, store.ErrRoleName), errors.Is(err, store.ErrRoleUsed), errors.Is(err, store.ErrRoleOff), errors.Is(err, store.ErrRoleMany):
		code = 409
	}
	if code == 500 {
		core.WriteError(w, code, "gagal menyimpan")
		return
	}
	core.WriteError(w, code, err.Error())
}

func rightList(rights []store.Right) string {
	out := make([]string, len(rights))
	for i, r := range rights {
		out[i] = string(r)
	}
	return strings.Join(out, ", ")
}

// RoleCreate: POST /api/roles {name, desc, rights}.
func RoleCreate(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	name, desc, rights, ok := roleInput(w, r)
	if !ok || !a.RequireStepUp(w, ss) {
		return
	}
	id, err := a.Store.AddRole(name, desc, rights, a.Now().Unix())
	if err != nil {
		roleFailed(w, err)
		return
	}
	a.Store.Audit(ss.User, "role_create", name+" ("+rightList(rights)+")", a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"id": store.RoleRef{Kind: store.RoleOperator, ID: id}.String()})
}

// roleTarget: the role in the path, which has to be one that can be changed.
func roleTarget(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) *store.Role {
	if !core.AdminOnly(w, ss) {
		return nil
	}
	ref, ok := store.ParseRole(r.PathValue("id"))
	if ok && ref.Kind != store.RoleOperator {
		core.WriteError(w, 400, "peran bawaan tidak bisa diubah")
		return nil
	}
	role := a.Store.RoleOf(ref.ID)
	if !ok || role == nil {
		core.WriteError(w, 404, store.ErrRoleGone.Error())
		return nil
	}
	return role
}

// RoleSave: POST /api/roles/{id} {name, desc, rights}.
func RoleSave(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	role := roleTarget(a, w, r, ss)
	if role == nil {
		return
	}
	name, desc, rights, ok := roleInput(w, r)
	if !ok || !a.RequireStepUp(w, ss) {
		return
	}
	ended, err := a.Store.SaveRole(role.ID, name, desc, rights)
	if err != nil {
		roleFailed(w, err)
		return
	}
	said := (store.Role{Seed: role.Seed, Name: name}).Titles()[0] + " (" + rightList(rights) + ")"
	if ended {
		said += " (sesi akunnya dicabut)"
	}
	a.Store.Audit(ss.User, "role_change", said, a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]bool{"ok": true})
}

// RoleEnable and RoleDisable: POST /api/roles/{id}/enable and /disable.
func RoleEnable(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	roleSwitch(a, w, r, ss, true)
}

func RoleDisable(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	roleSwitch(a, w, r, ss, false)
}

func roleSwitch(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, on bool) {
	role := roleTarget(a, w, r, ss)
	if role == nil {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	if err := a.Store.SetRoleOn(role.ID, on); err != nil {
		roleFailed(w, err)
		return
	}
	act := map[bool]string{true: "role_enable", false: "role_disable"}[on]
	a.Store.Audit(ss.User, act, role.Titles()[0], a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]bool{"ok": true})
}

// RoleRemove: POST /api/roles/{id}/remove {confirm}: the name as it is shown, for an example in either language.
func RoleRemove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	role := roleTarget(a, w, r, ss)
	if role == nil {
		return
	}
	var in struct{ Confirm string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !slices.Contains(role.Titles(), in.Confirm) {
		core.WriteError(w, 400, "ketik ulang nama peran untuk konfirmasi")
		return
	}
	if users, err := a.Store.RoleUsers(); err == nil && len(users[role.Ref()]) > 0 { // said before the password is asked; RemoveRole decides
		roleFailed(w, store.ErrRoleUsed)
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	if err := a.Store.RemoveRole(role.ID); err != nil {
		roleFailed(w, err)
		return
	}
	a.Store.Audit(ss.User, "role_remove", role.Titles()[0], a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]bool{"ok": true})
}
