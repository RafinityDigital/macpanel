package main

import (
	"os"
	"os/exec"
	"regexp"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/crypto"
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
