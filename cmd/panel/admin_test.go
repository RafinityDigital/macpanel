package main

import (
	"os"
	"os/exec"
	"regexp"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// The account commands in Terminal are the last resort of an owner who is locked out, so they are tested as a real process: this test binary runs main().
func TestMain(m *testing.M) {
	if os.Getenv("PANEL_TEST_MAIN") == "1" {
		readKey = func(string) ([]byte, error) { return make([]byte, 32), nil }
		main()
		os.Exit(0)
	}
	os.Exit(m.Run())
}

var self, _ = os.Executable()

func cliEnv(t *testing.T, more ...string) []string {
	return append([]string{"PANEL_TEST_MAIN=1", "HOME=" + t.TempDir(), "PATH=/usr/bin:/bin"}, more...) // never the panel.db of this machine
}

func panelCLIEnv(t *testing.T, db, stdin string, env []string, args ...string) (string, bool) {
	t.Helper()
	if len(args) > 0 {
		args = append(args, "-db", db)
	}
	c := exec.Command(self, args...)
	c.Env = cliEnv(t, env...)
	c.Stdin = strings.NewReader(stdin)
	b, err := c.CombinedOutput()
	return string(b), err == nil
}

func panelCLI(t *testing.T, db, stdin string, args ...string) (string, bool) {
	t.Helper()
	return panelCLIEnv(t, db, stdin, nil, args...)
}

func TestTheLastAdminCannotBeRemovedFromTheTerminal(t *testing.T) {
	e := testenv.NewEnv(t)
	st := e.App.Store
	last := [][]string{{"user", "disable", "admin"}, {"user", "role", "admin", "viewer"}, {"user", "remove", "admin"}}
	for _, a := range last {
		if out, ok := panelCLI(t, e.Dbp, "", a...); ok || !strings.Contains(out, "nol admin aktif") || st.AdminsExcept("") != 1 {
			t.Fatalf("%v: ok=%v %s", a, ok, out)
		}
	}
	if out, ok := panelCLI(t, e.Dbp, "", "user", "remove", "tidak-ada"); ok || !strings.Contains(out, "user tidak ada") {
		t.Fatalf("wrong name: ok=%v %s", ok, out)
	}
	if !st.CreateAccount("budi", crypto.HashPassword("kata-sandi-budi-123"), []byte{}, "admin", e.Now().Unix()) {
		t.Fatal("setup")
	}
	for _, a := range [][]string{{"user", "role", "admin", "viewer"}, {"user", "remove", "admin"}} {
		if out, ok := panelCLI(t, e.Dbp, "", a...); !ok {
			t.Fatalf("there is still another admin, but %v was refused: %s", a, out)
		}
	}
	if st.GetUser("admin") != nil || st.AdminsExcept("") != 1 {
		t.Fatal("admin should be removed and budi should remain")
	}
}

func TestAnOwnerWhoIsLockedOutGetsBackIn(t *testing.T) {
	e := testenv.NewEnv(t)
	st := e.App.Store
	if out, ok := panelCLI(t, e.Dbp, "terlalu\n", "user", "passwd", "admin", "--password-stdin"); ok || !strings.Contains(out, "minimal 12") {
		t.Fatalf("short password: ok=%v %s", ok, out)
	}
	if out, ok := panelCLI(t, e.Dbp, "sandi-baru-yang-panjang\n", "user", "passwd", "admin", "--password-stdin"); !ok || !crypto.VerifyPassword(st.GetUser("admin").PassHash, "sandi-baru-yang-panjang") {
		t.Fatalf("passwd: ok=%v %s", ok, out)
	}
	if out, ok := panelCLI(t, e.Dbp, "", "user", "2fa", "off", "admin"); !ok || st.GetUser("admin").TOTPOn {
		t.Fatalf("2fa off: ok=%v %s", ok, out)
	}
	out, ok := panelCLI(t, e.Dbp, "", "user", "reset", "admin")
	temp := regexp.MustCompile(`(?m)^\s+(\S{20})$`).FindStringSubmatch(out)
	if !ok || temp == nil || !crypto.VerifyPassword(st.GetUser("admin").PassHash, temp[1]) || !st.GetUser("admin").MustChange {
		t.Fatalf("reset: ok=%v %s", ok, out)
	}
	if out, ok := panelCLI(t, e.Dbp, "", "audit", "verify"); !ok || !strings.Contains(out, "rantai audit utuh (3 baris)") {
		t.Fatalf("audit: ok=%v %s", ok, out)
	}
}

// The Users page does the same. A "full" token of a read-only account only reads; it must not become a full one when the account is made an admin.
func TestAnotherRoleFromTheTerminalRevokesTheTokens(t *testing.T) {
	e := testenv.NewEnv(t)
	st := e.App.Store
	st.CreateAccount("budi", "x", []byte{}, store.RoleViewer, 1)
	st.CreateAccount("siti", "x", []byte{}, store.RoleViewer, 1)
	tok, _, _ := st.AddToken(st.GetUser("budi").ID, "skrip", "full", 90, e.Now())
	other, _, _ := st.AddToken(st.GetUser("siti").ID, "skrip", "full", 90, e.Now())
	out, ok := panelCLI(t, e.Dbp, "", "user", "role", "budi", "admin")
	if !ok || !strings.Contains(out, "sesi aktif dan token API-nya dicabut") {
		t.Errorf("ok=%v %s", ok, out)
	}
	if ss := st.TokenSession(tok, "127.0.0.1", e.Now()); ss != nil {
		t.Errorf("the token still works, as %s %s", ss.Role, ss.Scope)
	}
	if st.TokenSession(other, "127.0.0.1", e.Now()) == nil {
		t.Error("the token of another account is gone")
	}
	if out, _ := panelCLI(t, e.Dbp, "", "user", "role", "siti", "viewer", "--lang", "en"); !strings.Contains(out, "active sessions and API tokens were revoked") {
		t.Error(out)
	}
}

func TestTokensFromTheTerminalSayWhatTheyCanDo(t *testing.T) {
	e := testenv.NewEnv(t)
	st := e.App.Store
	for _, role := range []string{store.RoleViewer, store.RoleOperator} {
		st.CreateAccount("si-"+role, "x", []byte{}, role, 1)
	}
	create := func(user, scope string, more ...string) (string, bool) {
		return panelCLI(t, e.Dbp, "", append([]string{"token", "create", user, "--name", "skrip", "--scope", scope}, more...)...)
	}
	if out, ok := create("si-operator", "read"); ok || !strings.Contains(out, "Hanya akun admin dan hanya-baca yang punya token API") || len(st.AllTokens(e.Now())) != 0 {
		t.Errorf("operator: ok=%v %s", ok, out)
	}
	if out, ok := create("si-operator", "read", "--lang", "en"); ok || !strings.Contains(out, "Only admin and read-only accounts have API tokens") {
		t.Errorf("operator: ok=%v %s", ok, out)
	}
	out, ok := create("si-viewer", "full")
	if rows := st.AllTokens(e.Now()); !ok || !strings.Contains(out, "(skrip, read, 90 hari)") || !strings.Contains(out, "hanya-baca") || len(rows) != 1 || rows[0].Scope != "read" {
		t.Errorf("read-only: ok=%v %s %+v", ok, out, rows)
	}
	if out, ok := create("si-viewer", "read"); !ok || strings.Contains(out, "hanya-baca") {
		t.Errorf("nothing to explain: ok=%v %s", ok, out)
	}
	if out, ok := create("admin", "full"); !ok || !strings.Contains(out, "(skrip, full, 90 hari)") {
		t.Errorf("admin: ok=%v %s", ok, out)
	}
}

func TestTheListOfUsersSaysWhichRoleTheyHave(t *testing.T) {
	e := testenv.NewEnv(t)
	st := e.App.Store
	own, err := st.AddRole("Frontend", "", []store.Right{store.RightView}, 1)
	if err != nil {
		t.Fatal(err)
	}
	for name, id := range map[string]int64{"bagas": 1, "dimas": 2, "nadia": own} {
		if err := st.AddAccount(store.NewAccount{Name: name, TOTPEnc: []byte{}, Role: store.RoleRef{Kind: store.RoleOperator, ID: id}}, 1); err != nil {
			t.Fatal(err)
		}
	}
	st.CreateAccount("lama", "x", []byte{}, store.RoleOperator, 1) // of an older panel
	st.CreateAccount("tamu", "x", []byte{}, store.RoleViewer, 1)
	list := func(more ...string) string {
		out, ok := panelCLI(t, e.Dbp, "", append([]string{"user", "list"}, more...)...)
		if !ok {
			t.Fatal(out)
		}
		return strings.Join(strings.Fields(out), " ")
	}
	if got := list(); got != "admin admin bagas Pengelola dimas Deploy lama Pengelola nadia Frontend tamu viewer" {
		t.Error(got)
	}
	if err := st.SetRoleOn(own, false); err != nil {
		t.Fatal(err)
	}
	if _, err := st.DB.Exec("UPDATE users SET role_id=99 WHERE name='dimas'"); err != nil {
		t.Fatal(err)
	}
	if got := list("--lang", "en"); got != "admin admin bagas Manager dimas (its role is gone; this account cannot sign in) lama Manager nadia Frontend (disabled) tamu viewer" {
		t.Error(got)
	}
	// Terminal only gives the two fixed roles: the others come with sites and databases.
	for _, role := range []string{"operator", "r1", "Deploy", "root", ""} {
		if out, ok := panelCLI(t, e.Dbp, "", "user", "role", "tamu", role); ok || !strings.Contains(out, "admin|viewer") {
			t.Errorf("%q: ok=%v %s", role, ok, out)
		}
	}
	if out, ok := panelCLI(t, e.Dbp, "", "user", "role", "bagas", "viewer"); !ok {
		t.Error(out)
	}
	if rows := st.UserRows(); rows[1].Role != (store.RoleRef{Kind: store.RoleViewer}) || rows[5].Role.Kind != store.RoleViewer {
		t.Errorf("%+v", rows)
	}
}
