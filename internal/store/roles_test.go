package store

import (
	"errors"
	"fmt"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"
)

func rolesStore(t *testing.T) (*Store, string) {
	t.Helper()
	p := filepath.Join(t.TempDir(), "p.db")
	return reopen(t, p), p
}

// reopen is the next start of the panel, or a command in Terminal next to it.
func reopen(t *testing.T, path string) *Store {
	t.Helper()
	st, err := OpenStore(path)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { st.DB.Close() })
	return st
}

func mustExec(t *testing.T, st *Store, q string, args ...any) {
	t.Helper()
	if _, err := st.DB.Exec(q, args...); err != nil {
		t.Fatal(err)
	}
}

func rolesNow(t *testing.T, st *Store) []Role {
	t.Helper()
	all, err := st.Roles()
	if err != nil {
		t.Fatal(err)
	}
	return all
}

func addRole(t *testing.T, st *Store, name string, rights ...Right) RoleRef {
	t.Helper()
	id, err := st.AddRole(name, "", rights, 1)
	if err != nil {
		t.Fatal(name, err)
	}
	return RoleRef{Kind: RoleOperator, ID: id}
}

// signIn gives an account this role and signs it in.
func signIn(t *testing.T, st *Store, name string, role RoleRef, ac Access) string {
	t.Helper()
	if st.GetUser(name) == nil && !st.CreateAccount(name, "x", []byte("x"), RoleViewer, 1) {
		t.Fatal("no account")
	}
	if err := st.SetRoleAccess(name, role, ac); err != nil {
		t.Fatal(name, err)
	}
	tok, _ := st.NewSession(st.GetUser(name).ID, "full", time.Now())
	return tok
}

func TestARightWithoutWhatItNeedsIsOff(t *testing.T) {
	for _, c := range []struct{ picked, want string }{
		{"", ""}, {"deploy", ""}, {"hook view", "view"}, {"hook deploy", ""}, {"hook deploy view", "view deploy hook"}, {"queue env config copies", ""},
		{"logins dbUsers dbBackup", "dbBackup dbUsers logins"}, {"view view", "view"}, {"view root admin", "view"},
	} {
		picked := []Right{}
		for _, r := range strings.Fields(c.picked) {
			picked = append(picked, Right(r))
		}
		got := []string{}
		for _, r := range Given(picked) {
			got = append(got, string(r))
		}
		if strings.Join(got, " ") != c.want {
			t.Errorf("%s: %v, want %s", c.picked, got, c.want)
		}
	}
	if !slices.Equal(Given(AllRights), AllRights) {
		t.Errorf("all of them: %v", Given(AllRights))
	}
}

func TestTheIDOfARole(t *testing.T) {
	for _, s := range []string{"admin", "viewer", "r1", "r120"} {
		if ref, ok := ParseRole(s); !ok || ref.String() != s {
			t.Errorf("%s: %v %v", s, ref, ok)
		}
	}
	for _, s := range []string{"", "operator", "r", "r0", "r-1", "r+1", "r01", "1", "R1", "r1 ", "r1x", "r99999999999999999999", "root", "Admin"} {
		if ref, ok := ParseRole(s); ok {
			t.Errorf("%q was taken for %v", s, ref)
		}
	}
}

func TestTheExamplesAreMadeOnce(t *testing.T) {
	st, p := rolesStore(t)
	all := rolesNow(t, st)
	if len(all) != 2 || all[0].Seed != SeedManager || all[1].Seed != SeedDeploy || all[0].Name+all[0].Desc+all[1].Name+all[1].Desc != "" || !all[0].On || !all[1].On {
		t.Fatalf("%+v", all)
	}
	if want := slices.DeleteFunc(slices.Clone(AllRights), func(r Right) bool { return r == RightQueue || r == RightLogins }); !slices.Equal(all[0].Rights, want) {
		t.Errorf("Manager: %v", all[0].Rights)
	}
	if !slices.Equal(all[1].Rights, []Right{RightView, RightDeploy}) {
		t.Errorf("Deploy: %v", all[1].Rights)
	}
	for _, r := range all {
		if err := st.RemoveRole(r.ID); err != nil {
			t.Fatal(err)
		}
	}
	if all := rolesNow(t, reopen(t, p)); len(all) != 0 {
		t.Errorf("deleted examples came back: %+v", all)
	}
	if ref := addRole(t, st, "Baru", RightView); ref.ID != 3 {
		t.Errorf("the id of a deleted role was used again: %v", ref)
	}
}

// What an older panel leaves behind: role operator and no id of a role.
func TestOperatorsOfAnOlderPanelGetTheExampleManager(t *testing.T) {
	st, p := rolesStore(t)
	deploy := RoleRef{Kind: RoleOperator, ID: 2}
	old := func(name string) string {
		t.Helper()
		tok := signIn(t, st, name, RoleRef{Kind: RoleOperator, ID: 1}, Access{Sites: []string{"toko"}, DBs: []string{"pgsql/toko"}})
		mustExec(t, st, "UPDATE users SET role_id=0 WHERE name=?", name)
		return tok
	}
	tok := old("budi")
	kept := signIn(t, st, "siti", deploy, Access{Sites: []string{"blog"}})
	if st.GetSession(tok, time.Now(), 0) != nil {
		t.Error("an operator without a role is signed in")
	}
	st = reopen(t, p)
	ss := st.GetSession(tok, time.Now(), 0)
	if ss == nil || ss.RoleSeed != SeedManager || !slices.Equal(ss.Rights, managerRights) || !ss.Access.Site("toko") || !ss.Access.DB("pgsql", "toko") || len(ss.Access.Sites)+len(ss.Access.DBs) != 2 {
		t.Fatalf("%+v", ss)
	}
	if ss := st.GetSession(kept, time.Now(), 0); ss == nil || ss.RoleID != deploy.ID {
		t.Errorf("an account that had a role got another one: %+v", ss)
	}

	// The example was deleted, and its name given away.
	if err := st.SetRoleAccess("budi", deploy, Access{}); err != nil {
		t.Fatal(err)
	}
	if err := st.RemoveRole(1); err != nil {
		t.Fatal(err)
	}
	taken := addRole(t, st, "manager", RightView)
	mustExec(t, st, "UPDATE users SET role_id=0 WHERE name='budi'")
	st = reopen(t, p)
	all := rolesNow(t, st)
	if len(all) != 3 || all[2].Seed != SeedManager || all[2].Name != "Operator" || !slices.Equal(all[2].Rights, managerRights) || all[2].ID == taken.ID {
		t.Fatalf("%+v", all)
	}
	if u := st.UserRows(); u[0].Role != all[2].Ref() {
		t.Errorf("%+v", u)
	}
	// Saving it again with the same name is fine, although nobody else can take it.
	if _, err := st.SaveRole(all[2].ID, "Operator", "lama", managerRights); err != nil {
		t.Error(err)
	}
}

func TestAnAdminOfAnOlderPanelKeepsNoRole(t *testing.T) {
	st, p := rolesStore(t)
	signIn(t, st, "budi", RoleRef{Kind: RoleOperator, ID: 2}, Access{Sites: []string{"toko"}})
	mustExec(t, st, "UPDATE users SET role='viewer' WHERE name='budi'")
	if err := st.RemoveRole(2); err != nil {
		t.Errorf("a read-only account does not use a role: %v", err)
	}
	st = reopen(t, p)
	var id int64
	if err := st.DB.QueryRow("SELECT role_id FROM users WHERE name='budi'").Scan(&id); err != nil || id != 0 {
		t.Errorf("%d %v", id, err)
	}
}

// An older panel does not know role_id, and holds only operators to what was chosen for them.
func TestEveryRoleIsAnOperatorForAnOlderPanel(t *testing.T) {
	st, _ := rolesStore(t)
	for i, rights := range [][]Right{{RightView}, {RightLogins}, {RightDBBackup}, AllRights} {
		name := fmt.Sprintf("akun-%d", i)
		ref := addRole(t, st, name, rights...)
		if err := st.AddAccount(NewAccount{Name: name, TOTPEnc: []byte("x"), Role: ref, Access: Access{Sites: []string{"toko"}}}, 1); err != nil {
			t.Fatal(err)
		}
		var kind string
		if err := st.DB.QueryRow("SELECT role FROM users WHERE name=?", name).Scan(&kind); err != nil || kind != "operator" {
			t.Errorf("%v: stored as %q %v", rights, kind, err)
		}
	}
}

func TestNobodyIsSignedInWithARoleThatIsNotPlainlyRight(t *testing.T) {
	broken := map[string]string{
		"no role":                      "UPDATE users SET role_id=0 WHERE name='budi'",
		"a role that is gone":          "DELETE FROM roles WHERE id=1",
		"another role that is gone":    "UPDATE users SET role_id=77 WHERE name='budi'",
		"a role that is off":           "UPDATE roles SET disabled=1",
		"a role that is off, oddly":    "UPDATE roles SET disabled=7",
		"rights that are no list":      "UPDATE roles SET rights='view,deploy'",
		"rights that are cut off":      `UPDATE roles SET rights='["view","dep'`,
		"rights that are another kind": `UPDATE roles SET rights='{"view":true}'`,
		"no rights":                    "UPDATE roles SET rights='[]'",
		"nothing":                      "UPDATE roles SET rights=''",
		"null":                         "UPDATE roles SET rights='null'",
		"only rights of a newer panel": `UPDATE roles SET rights='["everything"]'`,
		"only what needs another one":  `UPDATE roles SET rights='["deploy","hook"]'`,
		"a kind of a newer panel":      "UPDATE users SET role='auditor' WHERE name='budi'",
		"no kind":                      "UPDATE users SET role='' WHERE name='budi'",
	}
	for why, q := range broken {
		st, _ := rolesStore(t)
		tok := signIn(t, st, "budi", RoleRef{Kind: RoleOperator, ID: 1}, Access{Sites: []string{"toko"}})
		half, _ := st.NewSession(st.GetUser("budi").ID, "pwd", time.Now())
		key, _, _ := st.AddToken(st.GetUser("budi").ID, "x", "full", 1, time.Now())
		if st.GetSession(tok, time.Now(), 0) == nil || st.GetSession(half, time.Now(), 0) == nil || st.GetUser("budi").Disabled {
			t.Fatal("not signed in to begin with")
		}
		mustExec(t, st, q)
		if st.GetSession(tok, time.Now(), 0) != nil || st.GetSession(half, time.Now(), 0) != nil {
			t.Errorf("%s: still signed in", why)
		}
		if u := st.GetUser("budi"); u == nil || !u.Disabled {
			t.Errorf("%s: can sign in: %+v", why, u)
		}
		if r := st.AccountRows(""); len(r) != 1 || r[0].RoleOn {
			t.Errorf("%s: the list does not say so: %+v", why, r)
		}
		if ss := st.TokenSession(key, "", time.Now()); ss != nil && (ss.Role != RoleOperator || len(ss.Rights) > 0) {
			t.Errorf("%s: a token gives %+v", why, ss)
		}
	}
}

func TestARightThatIsNotKnownIsLeftOut(t *testing.T) {
	st, _ := rolesStore(t)
	tok := signIn(t, st, "budi", RoleRef{Kind: RoleOperator, ID: 1}, Access{Sites: []string{"toko"}})
	mustExec(t, st, `UPDATE roles SET rights='["view","everything","env"]' WHERE id=1`)
	if ss := st.GetSession(tok, time.Now(), 0); ss == nil || !slices.Equal(ss.Rights, []Right{RightView, RightEnv}) || ss.Can("everything") || ss.Can(RightDeploy) || !ss.Can(RightEnv) {
		t.Errorf("%+v", ss)
	}
}

func TestOnlyLimitedAccountsAreHeldToRights(t *testing.T) {
	st, _ := rolesStore(t)
	for _, kind := range []string{RoleAdmin, RoleViewer} {
		tok := signIn(t, st, "budi", RoleRef{Kind: kind}, Access{Sites: []string{"toko"}})
		ss := st.GetSession(tok, time.Now(), 0)
		if ss == nil || ss.Limited() || ss.Can(RightView) || ss.RoleID != 0 || len(ss.Access.Sites) != 0 {
			t.Errorf("%s: %+v", kind, ss)
		}
	}
	for _, kind := range []string{RoleOperator, "auditor", ""} {
		if ss := (&Session{Role: kind}); !ss.Limited() || ss.Can(RightView) {
			t.Errorf("%q is not limited", kind)
		}
	}
}

func TestTurningARoleOffOrChangingItsRightsEndsTheSessions(t *testing.T) {
	st, _ := rolesStore(t)
	a, b := addRole(t, st, "Satu", RightView, RightEnv), addRole(t, st, "Dua", RightView)
	in := func(tok string) bool { return st.GetSession(tok, time.Now(), 0) != nil }
	other := signIn(t, st, "siti", b, Access{Sites: []string{"toko"}})
	for what, c := range map[string]struct {
		do   func() error
		ends bool
	}{
		"another name":        {func() error { _, err := st.SaveRole(a.ID, "Tiga", "", []Right{RightView, RightEnv}); return err }, false},
		"another description": {func() error { _, err := st.SaveRole(a.ID, "Tiga", "x", []Right{RightEnv, RightView}); return err }, false},
		"fewer rights":        {func() error { _, err := st.SaveRole(a.ID, "Tiga", "", []Right{RightView}); return err }, true},
		"more rights":         {func() error { _, err := st.SaveRole(a.ID, "Tiga", "", AllRights); return err }, true},
		"off": {func() error {
			return errors.Join(st.SetRoleOn(a.ID, false), st.SetRoleOn(a.ID, true)) // on again: whoever was signed in has to do that again
		}, true},
	} {
		if _, err := st.SaveRole(a.ID, "Satu", "", []Right{RightView, RightEnv}); err != nil {
			t.Fatal(err)
		}
		tok := signIn(t, st, "budi", a, Access{Sites: []string{"toko"}})
		if err := c.do(); err != nil {
			t.Fatal(what, err)
		}
		if in(tok) == c.ends {
			t.Errorf("%s: signed in %v", what, in(tok))
		}
	}
	if !in(other) {
		t.Error("an account with another role was signed out")
	}
	for _, err := range []error{st.SetRoleOn(99, true), st.SetRoleOn(99, false), st.RemoveRole(99)} {
		if !errors.Is(err, ErrRoleGone) {
			t.Error(err)
		}
	}
}

func TestTheNameOfARoleBelongsToOneRole(t *testing.T) {
	st, _ := rolesStore(t)
	front := addRole(t, st, "Frontend", RightView)
	free := func(name string, want error) {
		t.Helper()
		id, err := st.AddRole(name, "", []Right{RightView}, 1)
		if !errors.Is(err, want) || (want == nil) != (err == nil) {
			t.Errorf("%s: %v, want %v", name, err, want)
		}
		if err == nil {
			_ = st.RemoveRole(id)
		}
	}
	for _, n := range []string{"frontend", "FRONTEND", "admin", "Hanya-Baca", "read-only", "viewer", "operator", "Pengelola", "manager", "DEPLOY"} {
		free(n, ErrRoleName)
	}
	free("", ErrRoleEmpty)
	free("Front end", nil)
	// Once an example has a name of its own, the words for it are free, and it cannot go back to having none.
	if _, err := st.SaveRole(2, "", "tetap contoh", []Right{RightView}); err != nil {
		t.Errorf("an example without a name: %v", err)
	}
	if _, err := st.SaveRole(2, "Deploy", "", []Right{RightView}); err != nil {
		t.Errorf("an example may be called what it is shown as: %v", err)
	}
	if _, err := st.SaveRole(2, "Rilis", "", []Right{RightView}); err != nil {
		t.Error(err)
	}
	free("deploy", nil)
	for _, id := range []int64{2, front.ID} {
		if _, err := st.SaveRole(id, "", "", []Right{RightView}); !errors.Is(err, ErrRoleEmpty) {
			t.Errorf("role %d without a name: %v", id, err)
		}
	}
	for name, want := range map[string]error{"rilis": ErrRoleName, "Manager": ErrRoleName, "Operator": ErrRoleName, "frontend": nil} {
		if _, err := st.SaveRole(front.ID, name, "", []Right{RightView}); !errors.Is(err, want) {
			t.Errorf("%s: %v, want %v", name, err, want)
		}
	}
}

func TestThereAreNotMoreRolesThanAnybodyCanRead(t *testing.T) {
	st, _ := rolesStore(t)
	for i := len(rolesNow(t, st)); i < MaxRoles; i++ {
		addRole(t, st, fmt.Sprint("peran ", i), RightView)
	}
	if _, err := st.AddRole("satu lagi", "", []Right{RightView}, 1); !errors.Is(err, ErrRoleMany) {
		t.Error(err)
	}
}

func TestARoleThatIsOffStaysWithWhoHasIt(t *testing.T) {
	st, _ := rolesStore(t)
	ref := addRole(t, st, "Magang", RightView)
	signIn(t, st, "budi", ref, Access{Sites: []string{"toko"}})
	signIn(t, st, "siti", RoleRef{Kind: RoleViewer}, Access{})
	if err := st.SetRoleOn(ref.ID, false); err != nil {
		t.Fatal(err)
	}
	if err := st.SetRoleAccess("budi", ref, Access{Sites: []string{"blog"}}); err != nil {
		t.Errorf("other sites for an account that has it: %v", err)
	}
	if err := st.SetRoleAccess("siti", ref, Access{}); !errors.Is(err, ErrRoleOff) {
		t.Errorf("given to another account: %v", err)
	}
	if err := st.AddAccount(NewAccount{Name: "wati", TOTPEnc: []byte("x"), Role: ref}, 1); !errors.Is(err, ErrRoleOff) || st.GetUser("wati") != nil {
		t.Errorf("a new account: %v", err)
	}
	if err := st.AddAccount(NewAccount{Name: "wati", TOTPEnc: []byte("x"), Role: RoleRef{Kind: RoleOperator, ID: 99}}, 1); !errors.Is(err, ErrRoleGone) || st.GetUser("wati") != nil {
		t.Errorf("a new account with a role that is not there: %v", err)
	}
	if err := st.SetRoleAccess("tidak-ada", ref, Access{}); !errors.Is(err, ErrNoAccount) {
		t.Error(err)
	}
	if u := st.UserRows(); u[1].Role.Kind != RoleViewer {
		t.Errorf("a refused role changed the account: %+v", u)
	}
}

// Somebody deletes a role while somebody else gives it to an account. Two stores on one file are what two processes are: nothing but the database keeps them apart.
func TestARoleCannotBeDeletedWhileItIsBeingGiven(t *testing.T) {
	st, p := rolesStore(t)
	other := reopen(t, p)
	signIn(t, st, "budi", RoleRef{Kind: RoleViewer}, Access{})
	given, removed := 0, 0
	for i := range 200 {
		ref := addRole(t, st, fmt.Sprint("peran ", i), RightView)
		var give, remove error
		var wg sync.WaitGroup
		start := make(chan struct{})
		for _, f := range []func(){
			func() { give = st.SetRoleAccess("budi", ref, Access{Sites: []string{"toko"}}) },
			func() {
				if i%2 == 0 { // deleting is quicker, and would always be first
					time.Sleep(50 * time.Microsecond)
				}
				remove = other.RemoveRole(ref.ID)
			},
		} {
			wg.Add(1)
			go func() { defer wg.Done(); <-start; f() }()
		}
		close(start)
		wg.Wait()
		switch {
		case give == nil && errors.Is(remove, ErrRoleUsed):
			given++
		case remove == nil && errors.Is(give, ErrRoleGone):
			removed++
		default:
			t.Fatalf("round %d: given %v, deleted %v", i, give, remove)
		}
		if u := st.UserRows()[0]; u.Role.Kind == RoleOperator && st.RoleOf(u.Role.ID) == nil {
			t.Fatalf("round %d: the account has a role that is gone", i)
		}
		if err := st.SetRoleAccess("budi", RoleRef{Kind: RoleViewer}, Access{}); err != nil {
			t.Fatal(err)
		}
		_ = st.RemoveRole(ref.ID) // there is room for 50
	}
	t.Logf("given %d times, deleted %d times", given, removed)
}

// The same for a name: both look whether it is free.
func TestTwoRolesCannotGetOneNameAtTheSameMoment(t *testing.T) {
	st, p := rolesStore(t)
	other := reopen(t, p)
	for i := range 40 {
		var wg sync.WaitGroup
		errs := make([]error, 2)
		for k, s := range []*Store{st, other} {
			wg.Add(1)
			go func() {
				defer wg.Done()
				_, errs[k] = s.AddRole(fmt.Sprint("sama ", i), "", []Right{RightView}, 1)
			}()
		}
		wg.Wait()
		if (errs[0] == nil) == (errs[1] == nil) {
			t.Fatalf("round %d: %v", i, errs)
		}
	}
}

// The panel starts while a command in Terminal opens the same database: the examples are still made once.
func TestTwoProcessesMakeTheExamplesOnce(t *testing.T) {
	for range 10 {
		p := filepath.Join(t.TempDir(), "p.db")
		reopen(t, p).DB.Exec("DELETE FROM settings; DELETE FROM roles")
		var wg sync.WaitGroup
		for range 4 {
			wg.Add(1)
			go func() {
				defer wg.Done()
				st, err := OpenStore(p)
				if err != nil {
					t.Error(err)
					return
				}
				st.DB.Close()
			}()
		}
		wg.Wait()
		if all := rolesNow(t, reopen(t, p)); len(all) != 2 {
			t.Fatalf("%+v", all)
		}
	}
}
