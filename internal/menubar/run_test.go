//go:build darwin

package menubar_test

import (
	"context"
	"io"
	"net"
	"net/http"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/menubar"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// The whole way: the socket where the app looks for it, a real connection, and nothing left behind when the panel stops.
func TestRunServesTheSummaryUntilThePanelStops(t *testing.T) {
	home, err := os.MkdirTemp("/tmp", "mb") // the path of a Unix socket is 104 characters at most
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(home)
	a := testenv.NewAppsEnv(t).App
	a.Home = home
	path := menubar.SocketPath(home)
	ctx, stop := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() { menubar.Run(ctx, a); close(done) }()

	c := http.Client{Timeout: 5 * time.Second, Transport: &http.Transport{DisableKeepAlives: true, DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
		return (&net.Dialer{}).DialContext(ctx, "unix", path)
	}}}
	var r *http.Response
	for range 100 {
		if r, err = c.Get("http://menubar/v1/summary?lang=en"); err == nil {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	if err != nil {
		t.Fatal(err)
	}
	b, _ := io.ReadAll(r.Body)
	r.Body.Close()
	if r.StatusCode != 200 || !strings.Contains(string(b), `"api":1`) {
		t.Errorf("%d %s", r.StatusCode, b)
	}
	stop()
	select {
	case <-done:
	case <-time.After(5 * time.Second):
		t.Fatal("still running")
	}
	if _, err := os.Lstat(path); !os.IsNotExist(err) {
		t.Errorf("the socket stays behind: %v", err)
	}
}
