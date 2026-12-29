//go:build darwin

package menubar

import (
	"bufio"
	"errors"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/fwhelper"
)

// short: a Unix socket path may have 104 characters at most, which t.TempDir() can exceed.
func short(t *testing.T) string {
	t.Helper()
	d, err := os.MkdirTemp("/tmp", "mb")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { os.RemoveAll(d) })
	return filepath.Join(d, "cfg", "menubar.sock")
}

func mode(t *testing.T, p string) os.FileMode {
	t.Helper()
	fi, err := os.Lstat(p)
	if err != nil {
		t.Fatal(err)
	}
	return fi.Mode().Perm()
}

func TestTheSocketIsOnlyForItsOwner(t *testing.T) {
	path := short(t)
	os.MkdirAll(filepath.Dir(path), 0o755) // made too open by something else
	ln, err := Listen(path)
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	if d, s := mode(t, filepath.Dir(path)), mode(t, path); d != 0o700 || s != 0o600 {
		t.Fatalf("folder %o, socket %o", d, s)
	}
}

func TestAnOldSocketIsReplacedAndAnythingElseIsLeftAlone(t *testing.T) {
	path := short(t)
	os.MkdirAll(filepath.Dir(path), 0o700)
	old, err := net.ListenUnix("unix", &net.UnixAddr{Name: path, Net: "unix"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := Listen(path); err == nil || !strings.Contains(err.Error(), "another panel") {
		t.Fatalf("a panel that still answers keeps its socket: %v", err)
	}
	old.SetUnlinkOnClose(false)
	old.Close()
	ln, err := Listen(path)
	if err != nil {
		t.Fatalf("a socket that nobody answers on must be replaced: %v", err)
	}
	ln.Close()

	target := filepath.Join(filepath.Dir(path), "precious")
	os.WriteFile(target, []byte("mine"), 0o600)
	for name, put := range map[string]func() error{
		"link":   func() error { return os.Symlink(target, path) },
		"file":   func() error { return os.WriteFile(path, []byte("mine"), 0o600) },
		"folder": func() error { return os.Mkdir(path, 0o700) },
	} {
		os.Remove(path)
		if err := put(); err != nil {
			t.Fatal(err)
		}
		before, _ := os.Lstat(path)
		if ln, err := Listen(path); err == nil {
			ln.Close()
			t.Errorf("%s: must be refused", name)
		}
		if after, err := os.Lstat(path); err != nil || after.Mode() != before.Mode() {
			t.Errorf("%s: was touched", name)
		}
	}
	// A link to a socket that nobody answers on would pass a check that follows links.
	os.Remove(path)
	dead := filepath.Join(filepath.Dir(path), "dead")
	d, err := net.ListenUnix("unix", &net.UnixAddr{Name: dead, Net: "unix"})
	if err != nil {
		t.Fatal(err)
	}
	d.SetUnlinkOnClose(false)
	d.Close()
	os.Symlink(dead, path)
	if ln, err := Listen(path); err == nil {
		ln.Close()
		t.Error("a link to a socket must be refused")
	}
	if fi, err := os.Lstat(path); err != nil || fi.Mode().Type() != os.ModeSymlink {
		t.Error("the link was replaced")
	}
	if b, _ := os.ReadFile(target); string(b) != "mine" {
		t.Error("the target of the link was changed")
	}
}

// ask sends one request over a real socket. An empty status = the connection was closed without an answer.
func ask(t *testing.T, path, req string) (string, string) {
	t.Helper()
	c, err := net.DialTimeout("unix", path, 3*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	c.SetDeadline(time.Now().Add(5 * time.Second))
	io.WriteString(c, req+"\r\nHost: menubar\r\n\r\n")
	r, err := http.ReadResponse(bufio.NewReader(c), nil)
	if err != nil {
		return "", ""
	}
	defer r.Body.Close()
	b, _ := io.ReadAll(r.Body)
	return r.Status[:3], string(b)
}

func TestOnlyTheOwnerIsAnswered(t *testing.T) {
	me := os.Getuid()
	for name, c := range map[string]struct {
		uid  int
		peer func(net.Conn) (int, error)
		want string
	}{
		"owner":     {me, fwhelper.PeerUID, "200"}, // the kernel tells who it is
		"other":     {me + 1, fwhelper.PeerUID, ""},
		"unreadble": {me, func(net.Conn) (int, error) { return me, errors.New("unknown") }, ""},
	} {
		path := short(t)
		ln, err := Listen(path)
		if err != nil {
			t.Fatal(err)
		}
		g := ln.(guarded)
		g.uid, g.peer = c.uid, c.peer
		srv := &http.Server{Handler: http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { io.WriteString(w, "summary") })}
		go srv.Serve(g)
		if got, _ := ask(t, path, "GET /v1/summary?lang=id HTTP/1.1"); got != c.want {
			t.Errorf("%s: %q, want %q", name, got, c.want)
		}
		srv.Close()
	}
	path := short(t)
	ln, err := Listen(path)
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	if g := ln.(guarded); g.uid != me {
		t.Errorf("the socket is for uid %d, the panel runs as %d", g.uid, me)
	}
}

func TestOnlyKnownLanguagesAreAParameter(t *testing.T) {
	for raw, want := range map[string]bool{"lang=id": true, "lang=en": true, "": false, "lang=": false, "lang=fr": false, "lang=id&lang=en": false, "lang=id&x=1": false, "x=1": false, "lang=%zz": false} {
		if _, ok := language(raw); ok != want {
			t.Errorf("%q: %v", raw, ok)
		}
	}
}

func TestTheAppIsAliveForAFewMinutesAfterItAsked(t *testing.T) {
	now := time.Unix(1_800_000_000, 0)
	a := &core.App{Now: func() time.Time { return now }}
	if alive(a) {
		t.Error("nobody has asked yet")
	}
	sawApp(a)
	if now = now.Add(aliveFor - time.Second); !alive(a) {
		t.Error("it asked a moment ago")
	}
	if now = now.Add(2 * time.Second); alive(a) {
		t.Error("it has been silent for too long")
	}
}
