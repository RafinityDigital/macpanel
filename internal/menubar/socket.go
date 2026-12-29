// Package menubar serves the menu bar app of this Mac (menubar/): one read-only summary of what the panel already knows, over a Unix socket that only the user
// who runs the panel can open. No token, no password and no Keychain are involved, and nothing can be changed through it.
package menubar

import (
	"context"
	"errors"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/fwhelper"
	"github.com/RafinityDigital/macpanel/internal/overview"
)

// SocketPath: next to the other settings of the panel. The app and `macpanel status` know the same path.
func SocketPath(home string) string { return filepath.Join(home, ".config/macminiops/menubar.sock") }

const (
	summaryPath = "/v1/summary"
	retryEvery  = 30 * time.Second // the old panel may still hold the socket while this one starts
	dialWait    = 500 * time.Millisecond
)

// guarded refuses every connection that does not come from uid, before a byte of it is read.
type guarded struct {
	net.Listener
	uid  int
	peer func(net.Conn) (int, error)
}

func (g guarded) Accept() (net.Conn, error) {
	for {
		c, err := g.Listener.Accept()
		if err != nil {
			return nil, err
		}
		if uid, err := g.peer(c); err == nil && uid == g.uid {
			return c, nil
		}
		_ = c.Close()
	}
}

// refused: why there is no socket. Only for the log of the panel.
type refused string

func (r refused) Error() string { return string(r) }

// clear makes room for the socket. Only a socket that nobody answers on is removed; a link or a file in its place is not ours.
func clear(path string) error {
	fi, err := os.Lstat(path)
	switch {
	case errors.Is(err, os.ErrNotExist):
		return nil
	case err != nil:
		return err
	case fi.Mode().Type() != os.ModeSocket:
		return refused(path + " is not a socket, so it was left alone")
	}
	if c, err := net.DialTimeout("unix", path, dialWait); err == nil {
		_ = c.Close()
		return refused("another panel answers on " + path)
	}
	return os.Remove(path)
}

// Listen opens the socket: its folder is 0700 and the socket 0600.
func Listen(path string) (net.Listener, error) {
	dir := filepath.Dir(path)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, err
	}
	if fi, err := os.Stat(dir); err != nil {
		return nil, err
	} else if fi.Mode().Perm()&0o077 != 0 {
		if err := os.Chmod(dir, 0o700); err != nil {
			return nil, err
		}
	}
	if err := clear(path); err != nil {
		return nil, err
	}
	ln, err := net.Listen("unix", path)
	if err != nil {
		return nil, err
	}
	if err := os.Chmod(path, 0o600); err != nil {
		_ = ln.Close()
		return nil, err
	}
	return guarded{Listener: ln, uid: os.Getuid(), peer: fwhelper.PeerUID}, nil
}

// Handler answers GET /v1/summary?lang=id|en and nothing else.
func Handler(a *core.App) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc(summaryPath, func(w http.ResponseWriter, r *http.Request) {
		lang, ok := language(r.URL.RawQuery)
		switch {
		case r.Method != http.MethodGet:
			http.Error(w, "GET only", http.StatusMethodNotAllowed)
		case !ok:
			http.Error(w, "one parameter: lang", http.StatusBadRequest)
		default:
			if r.UserAgent() == appAgent {
				sawApp(a)
			}
			core.WriteJSON(w, http.StatusOK, Read(a, lang))
		}
	})
	return mux
}

// language reads the only parameter there is: one of the languages of the phone messages.
func language(raw string) (string, bool) {
	q, err := url.ParseQuery(raw)
	if err != nil || len(q) != 1 || len(q["lang"]) != 1 || !overview.HasLang(q["lang"][0]) {
		return "", false
	}
	return q["lang"][0], true
}

// Run serves the socket until ctx ends. The panel works without it, so a failure is only written to the log.
func Run(ctx context.Context, a *core.App) {
	path, said := SocketPath(a.Home), ""
	for ctx.Err() == nil {
		ln, err := Listen(path)
		if err == nil {
			said = ""
			srv := &http.Server{Handler: Handler(a), ReadHeaderTimeout: 2 * time.Second, ReadTimeout: 2 * time.Second, WriteTimeout: 15 * time.Second, MaxHeaderBytes: 4 << 10}
			srv.SetKeepAlivesEnabled(false)
			stop := context.AfterFunc(ctx, func() { _ = srv.Close() })
			err = srv.Serve(ln)
			stop()
		}
		if ctx.Err() == nil && err.Error() != said {
			said = err.Error()
			log.Printf("menubar: %s", said)
		}
		select {
		case <-ctx.Done():
		case <-time.After(retryEvery):
		}
	}
}
