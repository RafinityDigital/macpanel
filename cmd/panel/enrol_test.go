package main

import (
	"context"
	"errors"
	"os/exec"
	"regexp"
	"runtime"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/qr"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/version"
)

// indonesian matches words that occur in every Indonesian sentence of this command and never in the English ones.
var indonesian = regexp.MustCompile(`(?i)\b(pakai|tidak|sudah|dibuat|dibangun|kata sandi|karakter|minimal|nama|kunci|untuk|semua|sesi|tampil|hari|sampai|terakhir|dicabut|dihapus|sekarang|utuh|baris|bawaan|perintah|dikenal|harus|jalankan|pekerjaan)\b`)

func TestTheVersionIsNamedAndNeverEmpty(t *testing.T) {
	db := t.TempDir() + "/p.db"
	for _, cmd := range []string{"version", "--version"} {
		if out, ok := panelCLI(t, db, "", cmd); !ok || !regexp.MustCompile(`^MacPanel dev \(dibangun \d{4}-\d\d-\d\d \d\d:\d\d\)\n$`).MatchString(out) {
			t.Fatalf("%s: ok=%v %q", cmd, ok, out)
		}
	}
	was, wasCommit, wasBuilt := version.Version, version.Commit, version.Built
	t.Cleanup(func() { version.Version, version.Commit, version.Built = was, wasCommit, wasBuilt })
	version.Version, version.Commit, version.Built = "v1.2.3-4-gabcdef0", "abcdef0", 0
	if got := versionText(); got != "MacPanel v1.2.3-4-gabcdef0 (commit abcdef0)" {
		t.Fatal(got)
	}
	version.Commit = ""
	if got := versionText(); got != "MacPanel v1.2.3-4-gabcdef0" {
		t.Fatal(got)
	}
}

// The installer is in English and sets MACPANEL_LANG=en: not one Indonesian sentence may slip in.
func TestEveryAnswerFollowsTheChosenLanguage(t *testing.T) {
	e := testenv.NewEnv(t)
	st := e.App.Store
	if !st.CreateAccount("budi", crypto.HashPassword("kata-sandi-budi-123"), []byte{}, "admin", e.Now().Unix()) {
		t.Fatal("setup")
	}
	const pw = "a-long-enough-password\n"
	for _, c := range []struct {
		stdin string
		args  []string
	}{
		{"", []string{}}, {"", []string{"nope"}}, {"", []string{"version"}}, {"", []string{"serve", "--addr", "0.0.0.0:1"}}, {"", []string{"job", "nope"}},
		{"", []string{"user", "add", "X"}}, {"", []string{"user", "add", "admin"}}, {"short\n", []string{"user", "add", "tamu", "--password-stdin"}},
		{"", []string{"user", "add", "tamu"}}, {pw, []string{"user", "add", "tamu", "--password-stdin", "--role", "viewer"}}, {"", []string{"user", "add", "lain", "--role", "x"}},
		{"", []string{"user", "list"}}, {"", []string{"user", "role", "tamu"}}, {"", []string{"user", "role", "tamu", "x"}}, {"", []string{"user", "role", "tamu", "admin"}},
		{"", []string{"user", "rename", "tamu"}}, {"", []string{"user", "rename", "tamu", "budi"}}, {"", []string{"user", "rename", "tamu", "tamu-baru"}},
		{"", []string{"user", "passwd", "X"}}, {"", []string{"user", "passwd", "nope"}}, {pw, []string{"user", "passwd", "budi", "--password-stdin"}},
		{"", []string{"user", "disable", "X"}}, {"", []string{"user", "disable", "budi"}}, {"", []string{"user", "enable", "budi"}}, {"", []string{"user", "enable", "nope"}},
		{"", []string{"user", "reset", "X"}}, {"", []string{"user", "reset", "budi"}}, {"", []string{"user", "2fa", "x"}}, {"", []string{"user", "2fa", "off", "budi"}}, {"", []string{"user", "2fa", "on", "budi"}},
		{"", []string{"token", "create", "X"}}, {"", []string{"token", "create", "budi"}}, {"", []string{"token", "create", "budi", "--name", "ci"}},
		{"", []string{"token", "create", "budi", "--name", "ci", "--scope", "read"}}, {"", []string{"token", "list"}}, {"", []string{"token", "revoke"}}, {"", []string{"token", "revoke", "99"}}, {"", []string{"token", "revoke", "1"}},
		{"", []string{"settings", "get"}}, {"", []string{"settings", "set", "x"}}, {"", []string{"settings", "set", "x", "y"}}, {"", []string{"settings", "set", "theme", "x"}}, {"", []string{"settings", "set", "name", "<"}},
		{"", []string{"settings", "set", "session-idle", "7"}}, {"", []string{"settings", "set", "session-idle", "60"}}, {"", []string{"check-conf", "X;"}},
		{"", []string{"user", "remove", "X"}}, {"", []string{"user", "remove", "tamu-baru"}}, {"", []string{"audit", "verify"}},
	} {
		out, _ := panelCLI(t, e.Dbp, c.stdin, append(c.args, "--lang", "en")...)
		if len(c.args) == 0 { // --lang is not a command: without arguments only the environment variable can choose the language
			out, _ = panelCLIEnv(t, e.Dbp, "", []string{"MACPANEL_LANG=en"})
		}
		if w := indonesian.FindString(out); w != "" || out == "" {
			t.Errorf("%v contains %q:\n%s", c.args, w, out)
		}
	}
	for _, c := range []struct{ env, flag, want string }{{"", "", "tidak dikenal"}, {"en", "", "unknown command"}, {"en", "id", "tidak dikenal"}, {"fr", "", "tidak dikenal"}} {
		args := []string{"nope"}
		if c.flag != "" {
			args = append(args, "--lang", c.flag)
		}
		if out, ok := panelCLIEnv(t, e.Dbp, "", []string{"MACPANEL_LANG=" + c.env}, args...); ok || !strings.Contains(out, c.want) {
			t.Errorf("MACPANEL_LANG=%q --lang %q: %s", c.env, c.flag, out)
		}
	}
	if out, ok := panelCLI(t, e.Dbp, "", "version", "--lang", "fr"); ok || strings.Contains(out, "MacPanel dev") {
		t.Errorf("an unknown language must be refused: %s", out)
	}
}

func TestARejectedPasswordIsExplainedAndAskedAgain(t *testing.T) {
	good := "kata-sandi-panjang"
	for name, c := range map[string]struct {
		typed []string
		want  string
		says  []string
	}{
		"right away":            {[]string{good, good}, good, nil},
		"too short":             {[]string{"abc-12", good, good}, good, []string{"6 karakter, minimal 12"}},
		"same as the name":      {[]string{"nama-akun-panjang", good, good}, good, []string{"sama dengan nama akun, dan paling panjang"}},
		"entries differ":        {[]string{good, good + "x", good, good}, good, []string{"Kedua isian tidak sama"}},
		"short, then different": {[]string{"", good, "x", good, good}, good, []string{"0 karakter", "Kedua isian tidak sama"}},
		"rejected every time":   {[]string{"a", "b", "c", "d", "e", good, good}, "", []string{"1 karakter"}},
		"terminal closed":       {[]string{"abc-12"}, "", []string{"6 karakter"}},
		"closed at the repeat":  {[]string{good}, "", nil},
	} {
		var said []string
		i := 0
		pw, err := askPassword("nama-akun-panjang", func(s string) { said = append(said, s) }, func(string) (string, error) {
			if i == len(c.typed) {
				return "", errors.New("EOF")
			}
			i++
			return c.typed[i-1], nil
		})
		all := strings.Join(said, "\n")
		if pw != c.want || (err == nil) != (c.want != "") || !strings.Contains(said[0], "minimal 12 karakter") {
			t.Errorf("%s: %q, %v\n%s", name, pw, err, all)
		}
		for _, s := range c.says {
			if !strings.Contains(strings.Join(said[1:], "\n"), s) {
				t.Errorf("%s: does not mention %q:\n%s", name, s, all)
			}
		}
		for _, typed := range c.typed {
			if len(typed) > 5 && strings.Contains(all, typed) {
				t.Errorf("%s: the entry shows on screen", name)
			}
		}
	}
}

func TestTheTerminalCodeAdaptsToTheWindow(t *testing.T) {
	c, _ := qr.Encode(crypto.OtpauthURI("admin", make([]byte, 20)))
	wide := len(c) + 2*qr.Quiet
	for _, s := range []struct {
		w, h      int
		code, cut bool
	}{{0, 0, true, false}, {80, 24, true, false}, {wide, 60, true, false}, {80, 10, true, true}, {wide - 1, 60, false, false}} {
		out := qrBlock(c, s.w, s.h)
		if strings.Contains(out, c.Terminal()) != s.code || strings.Contains(out, "terpotong") != s.cut || strings.Contains(out, "terlalu sempit") == s.code {
			t.Errorf("%dx%d: %s", s.w, s.h, out)
		}
	}
}

// A real process on a pty: what the owner sees when creating the first account.
func TestCreatingTheFirstAccountInARealTerminal(t *testing.T) {
	if runtime.GOOS != "darwin" {
		t.Skip("`script` takes other arguments on Linux")
	}
	e := testenv.NewEnv(t)
	run := func(typed, name string) (string, bool) {
		// Without a limit a command that waits for more input would only fail when the whole test run times out.
		ctx, stop := context.WithTimeout(t.Context(), 20*time.Second)
		defer stop()
		c := exec.CommandContext(ctx, "/usr/bin/script", "-q", "/dev/null", self, "user", "add", name, "-db", e.Dbp)
		c.WaitDelay = time.Second
		c.Env = cliEnv(t, "TERM=xterm-256color")
		c.Stdin = strings.NewReader(typed)
		b, err := c.CombinedOutput()
		return strings.ReplaceAll(string(b), "\r\n", "\n"), err == nil
	}
	out, ok := run("pendek\nkata-sandi-panjang\nsalah-ketik-di-sini\nkata-sandi-panjang\nkata-sandi-panjang\n", "pemilik")
	uri := regexp.MustCompile(`otpauth://\S+`).FindString(out)
	c, _ := qr.Encode(uri)
	if !ok || uri == "" || !strings.Contains(out, c.Terminal()) {
		t.Fatalf("ok=%v, URI of %d bytes: the QR code is missing or is not the printed URI", ok, len(uri))
	}
	for _, s := range []string{"Terlalu pendek: 6 karakter", "Kedua isian tidak sama", "User dibuat: pemilik", "SIMPAN sekarang"} {
		if !strings.Contains(out, s) {
			t.Errorf("missing %q", s)
		}
	}
	if u := e.App.Store.GetUser("pemilik"); u == nil || !crypto.VerifyPassword(u.PassHash, "kata-sandi-panjang") || !u.TOTPOn {
		t.Fatal("the account was not created with the typed password")
	}
	if out, ok = run(strings.Repeat("pendek\n", 9), "lain"); ok || e.App.Store.GetUser("lain") != nil || strings.Contains(out, "otpauth") {
		t.Fatalf("five rejections must end in failure without an account: ok=%v %s", ok, out)
	}
	if out, ok = run("", "pemilik"); ok || !strings.Contains(out, "nama sudah dipakai") || strings.Contains(out, "Kata sandi:") {
		t.Fatalf("a name that is taken must be reported before asking for a password: ok=%v %s", ok, out)
	}
}

// In a file or a pipe (CI, logs) a QR code is only noise; the key is still there.
func TestAnAccountMadeByAScriptPrintsNoCode(t *testing.T) {
	e := testenv.NewEnv(t)
	out, ok := panelCLI(t, e.Dbp, "kata-sandi-panjang\n", "user", "add", "ci-admin", "--password-stdin")
	if !ok || strings.ContainsAny(out, "█▀▄\x1b") || !regexp.MustCompile(`(?m)^User dibuat: ci-admin$`).MatchString(out) || !regexp.MustCompile(`secret=[A-Z2-7]{32}&`).MatchString(out) {
		t.Fatalf("ok=%v %s", ok, out)
	}
}
