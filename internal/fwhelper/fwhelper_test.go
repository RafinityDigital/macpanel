package fwhelper

import (
	"context"
	"encoding/json"
	"errors"
	"net"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

type fake struct {
	mu        sync.Mutex
	calls     [][]string
	loadErr   error
	failTimes int // the loader fails this many times, then succeeds; -1 = always fails (when loadErr is set)
	rules     string
}

func (f *fake) run(_ context.Context, name string, args ...string) ([]byte, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.calls = append(f.calls, append([]string{name}, args...))
	switch {
	case name == "/loader":
		if f.loadErr != nil && f.failTimes != 0 {
			if f.failTimes > 0 {
				f.failTimes--
			}
			return []byte("pfctl gagal"), f.loadErr
		}
		return nil, nil
	case name == "/pfctl" && len(args) > 0 && args[0] == "-a":
		return []byte(f.rules), nil
	case name == "/pfctl":
		return []byte("Status: Enabled for 0 days"), nil
	}
	return nil, errors.New("perintah tak terduga: " + name)
}

func newServer(t *testing.T) (*Server, *fake, *time.Time) {
	t.Helper()
	d := t.TempDir()
	f := &fake{}
	now := time.Unix(1_800_000_000, 0)
	s := &Server{PortsFile: filepath.Join(d, "ports"), PendingFile: filepath.Join(d, "pending"), Loader: "/loader", Pfctl: "/pfctl", Anchor: "macminiops-block", AllowUID: -1, Run: f.run, Now: func() time.Time { return now }}
	return s, f, &now
}

func read(t *testing.T, p string) string {
	t.Helper()
	b, _ := os.ReadFile(p)
	return string(b)
}

func TestParseRenderRoundTripAndStrictness(t *testing.T) {
	m := map[int]string{8080: ModeTailnet, 3000: ModeNone}
	got, err := ParsePorts(RenderPorts(m))
	if err != nil || len(got) != 2 || got[8080] != ModeTailnet || got[3000] != ModeNone {
		t.Fatalf("roundtrip: %v %v", got, err)
	}
	for _, bad := range []string{"0 tailnet", "70000 none", "80 allow", "80", "80 none extra", "abc none", "-1 none"} {
		if _, err := ParsePorts(bad); err == nil {
			t.Errorf("should be rejected: %q", bad)
		}
	}
}

func TestValidate(t *testing.T) {
	cases := []struct {
		port     int
		mode     string
		existing int
		ok       bool
	}{
		{8080, ModeTailnet, 0, true}, {8080, ModeNone, 0, true}, {8080, ModeRemove, 0, true},
		{0, ModeNone, 0, false}, {65536, ModeNone, 0, false}, {-5, ModeNone, 0, false}, {8080, "allow", 0, false}, {8080, "", 0, false},
		{22, ModeTailnet, 0, false}, {22, ModeNone, 0, false}, {22, ModeRemove, 0, true},
		{443, ModeNone, 0, false}, {443, ModeTailnet, 0, true}, {9100, ModeNone, 0, false}, {53, ModeNone, 0, false}, {41641, ModeNone, 0, false},
		{8080, ModeTailnet, MaxPorts, false}, {8080, ModeRemove, MaxPorts, true},
	}
	for _, c := range cases {
		if err := Validate(c.port, c.mode, c.existing); (err == nil) != c.ok {
			t.Errorf("Validate(%d,%q,%d) = %v, harapan ok=%v", c.port, c.mode, c.existing, err, c.ok)
		}
	}
}

func TestSetWritesFileAndRunsOnlyFixedLoader(t *testing.T) {
	s, f, _ := newServer(t)
	f.rules = "block drop in quick proto tcp from any to any port = 8080\nblock drop in quick proto udp from any to any port = 8080\n"
	r := s.Do(Request{Op: "set", Port: 8080, Mode: ModeTailnet})
	if !r.OK || len(r.Ports) != 1 || r.Ports[0] != (Rule{8080, ModeTailnet}) {
		t.Fatalf("set: %+v", r)
	}
	if !strings.Contains(read(t, s.PortsFile), "8080 tailnet\n") {
		t.Fatal("the port list file was not written")
	}
	if len(r.Active) != 1 || r.Active[0] != 8080 || !r.PFEnabled {
		t.Fatalf("the active state should be read from pfctl: %+v", r)
	}
	for _, c := range f.calls {
		ok := (c[0] == "/loader" && len(c) == 2 && c[1] == "--once") || (c[0] == "/pfctl" && (len(c) == 5 || len(c) == 3))
		if !ok {
			t.Errorf("only loader --once and pfctl with fixed arguments may be run, got %v", c)
		}
	}
}

func TestRejectedRequestsTouchNothing(t *testing.T) {
	s, f, _ := newServer(t)
	for _, req := range []Request{{Op: "set", Port: 22, Mode: ModeNone}, {Op: "set", Port: 443, Mode: ModeNone}, {Op: "set", Port: 99999, Mode: ModeNone}, {Op: "set", Port: 80, Mode: "x"}, {Op: "set", Port: 8080, Mode: ModeNone, RevertAfter: MaxRevert + 1}, {Op: "rm -rf"}} {
		if r := s.Do(req); r.OK || r.Error == "" {
			t.Errorf("should be rejected: %+v -> %+v", req, r)
		}
	}
	if _, err := os.Stat(s.PortsFile); err == nil {
		t.Fatal("a rejected request must not write a file")
	}
	for _, c := range f.calls {
		if c[0] == "/loader" {
			t.Fatal("a rejected request must not load rules")
		}
	}
}

func TestLoaderFailureRestoresPreviousRules(t *testing.T) {
	s, f, _ := newServer(t)
	s.Do(Request{Op: "set", Port: 8080, Mode: ModeTailnet})
	before := read(t, s.PortsFile)
	f.loadErr, f.failTimes = errors.New("exit 1"), 1 // fails once (while applying), succeeds while restoring
	r := s.Do(Request{Op: "set", Port: 9000, Mode: ModeNone})
	if r.OK || !strings.Contains(r.Error, "dipulihkan") {
		t.Fatalf("should fail and report the restore: %+v", r)
	}
	if read(t, s.PortsFile) != before {
		t.Fatal("the port list should be back to what it was")
	}
}

func TestLoaderFailingEvenOnRestoreIsReportedHonestly(t *testing.T) {
	s, f, _ := newServer(t)
	s.Do(Request{Op: "set", Port: 8080, Mode: ModeTailnet})
	before := read(t, s.PortsFile)
	f.loadErr, f.failTimes = errors.New("exit 1"), -1
	r := s.Do(Request{Op: "set", Port: 9000, Mode: ModeNone})
	if r.OK || !strings.Contains(r.Error, "pemulihan juga gagal") {
		t.Fatalf("a failed restore should be reported as it is: %+v", r)
	}
	if read(t, s.PortsFile) != before {
		t.Fatal("the port list file should still be put back when loading fails")
	}
}

func TestRemoveMissingPortIsAnError(t *testing.T) {
	s, _, _ := newServer(t)
	if r := s.Do(Request{Op: "set", Port: 8080, Mode: ModeRemove}); r.OK {
		t.Fatal("removing a rule that does not exist should be an error")
	}
	s.Do(Request{Op: "set", Port: 8080, Mode: ModeNone})
	if r := s.Do(Request{Op: "set", Port: 8080, Mode: ModeRemove}); !r.OK || len(r.Ports) != 0 {
		t.Fatalf("hapus: %+v", r)
	}
}

func TestRevertTimerRestoresUnlessConfirmed(t *testing.T) {
	s, f, now := newServer(t)
	s.Do(Request{Op: "set", Port: 8080, Mode: ModeTailnet})
	orig := read(t, s.PortsFile)
	r := s.Do(Request{Op: "set", Port: 9000, Mode: ModeNone, RevertAfter: 60})
	if !r.OK || r.Pending == nil {
		t.Fatalf("there should be a rollback record: %+v", r)
	}
	*now = now.Add(59 * time.Second)
	s.Tick()
	if !strings.Contains(read(t, s.PortsFile), "9000 none") {
		t.Fatal("must not be rolled back before the time limit")
	}
	*now = now.Add(2 * time.Second)
	n := len(f.calls)
	s.Tick()
	if read(t, s.PortsFile) != orig || len(f.calls) == n {
		t.Fatal("after the time limit it should be rolled back and the rules reloaded")
	}
	if _, err := os.Stat(s.PendingFile); err == nil {
		t.Fatal("the rollback record should be deleted after the rollback")
	}
}

func TestConfirmCancelsRevert(t *testing.T) {
	s, _, now := newServer(t)
	s.Do(Request{Op: "set", Port: 9000, Mode: ModeNone, RevertAfter: 60})
	if r := s.Do(Request{Op: "confirm"}); !r.OK || r.Pending != nil {
		t.Fatalf("confirm: %+v", r)
	}
	*now = now.Add(time.Hour)
	s.Tick()
	if !strings.Contains(read(t, s.PortsFile), "9000 none") {
		t.Fatal("after the confirmation the rule should stay")
	}
	if r := s.Do(Request{Op: "confirm"}); r.OK {
		t.Fatal("confirm without a pending change should be an error")
	}
}

func TestChainedRevertRestoresStateBeforeTheWholeChain(t *testing.T) {
	s, _, now := newServer(t)
	s.Do(Request{Op: "set", Port: 8080, Mode: ModeTailnet})
	orig := read(t, s.PortsFile)
	s.Do(Request{Op: "set", Port: 9000, Mode: ModeNone, RevertAfter: 60})
	s.Do(Request{Op: "set", Port: 9001, Mode: ModeNone, RevertAfter: 60})
	*now = now.Add(2 * time.Minute)
	s.Tick()
	if read(t, s.PortsFile) != orig {
		t.Fatalf("should return to the state before the chain, got %q", read(t, s.PortsFile))
	}
}

func TestStartupTickRevertsExpiredPendingAfterRestart(t *testing.T) {
	s, _, now := newServer(t)
	s.Do(Request{Op: "set", Port: 8080, Mode: ModeTailnet})
	orig := read(t, s.PortsFile)
	s.Do(Request{Op: "set", Port: 9000, Mode: ModeNone, RevertAfter: 30})
	s2 := &Server{PortsFile: s.PortsFile, PendingFile: s.PendingFile, Loader: s.Loader, Pfctl: s.Pfctl, Anchor: s.Anchor, AllowUID: -1, Run: s.Run, Now: s.Now}
	*now = now.Add(time.Minute)
	s2.Tick()
	if read(t, s.PortsFile) != orig {
		t.Fatal("a helper that has just started should roll back a change that has expired")
	}
}

func TestCorruptPortsFileIsNeverOverwritten(t *testing.T) {
	s, _, _ := newServer(t)
	_ = os.WriteFile(s.PortsFile, []byte("ini bukan daftar port\n"), 0o644)
	if r := s.Do(Request{Op: "set", Port: 8080, Mode: ModeNone}); r.OK {
		t.Fatal("a corrupt file must not be overwritten")
	}
	if read(t, s.PortsFile) != "ini bukan daftar port\n" {
		t.Fatal("the contents of a corrupt file should stay")
	}
}

func roundTrip(t *testing.T, s *Server, uid int, peer int, raw string) Response {
	t.Helper()
	s.AllowUID = uid
	a, b := net.Pipe()
	go s.Handle(b, func(net.Conn) (int, error) { return peer, nil })
	_ = a.SetDeadline(time.Now().Add(5 * time.Second))
	go func() { _, _ = a.Write([]byte(raw)) }() // net.Pipe has no buffer: the write must not block a rejection that comes before reading
	var r Response
	_ = json.NewDecoder(a).Decode(&r)
	a.Close()
	return r
}

func TestHandleRejectsWrongUserAndMalformedInput(t *testing.T) {
	s, f, _ := newServer(t)
	if r := roundTrip(t, s, 501, 502, `{"op":"set","port":8080,"mode":"none"}`+"\n"); r.OK || r.Error != "tidak diizinkan" {
		t.Fatalf("another uid should be rejected: %+v", r)
	}
	if _, err := os.Stat(s.PortsFile); err == nil {
		t.Fatal("another uid must not change anything")
	}
	for _, raw := range []string{"bukan json\n", `{"op":"status","x":1}` + "\n", `{"op":"` + strings.Repeat("a", 2000) + `"}` + "\n"} {
		if r := roundTrip(t, s, 501, 501, raw); r.OK {
			t.Errorf("bad input should be rejected: %.40q", raw)
		}
	}
	if r := roundTrip(t, s, 501, 501, `{"op":"status"}`+"\n"); !r.OK || r.Version != Version {
		t.Fatalf("status from a valid uid: %+v", r)
	}
	for _, c := range f.calls {
		if c[0] == "/loader" {
			t.Fatal("must not load rules")
		}
	}
}

// The root process must not keep buffering a request without a line ending until its time limit.
func TestHandleStopsReadingAnOversizedRequest(t *testing.T) {
	s, f, _ := newServer(t)
	client, server := net.Pipe()
	go s.Handle(server, nil)
	_ = client.SetDeadline(time.Now().Add(5 * time.Second))
	sent := make(chan int, 1)
	go func() {
		n, _ := client.Write([]byte(strings.Repeat("a", 8<<20)))
		sent <- n
	}()
	var r Response
	if err := json.NewDecoder(client).Decode(&r); err != nil || r.OK || r.Error != "permintaan tidak valid" {
		t.Fatalf("a request of 8 MiB without a line ending should be rejected right away: %+v %v", r, err)
	}
	client.Close()
	if n := <-sent; n > 64<<10 {
		t.Fatalf("%d bytes were buffered, the request limit is %d", n, maxRequest)
	}
	if len(f.calls) != 0 {
		t.Fatalf("no command should have been run: %v", f.calls)
	}
}

func TestUninstallRunsFixedTeardownInOrderAndRemovesFilesBeforeSelfStop(t *testing.T) {
	s, f, _ := newServer(t)
	d := t.TempDir()
	a, b := filepath.Join(d, "a"), filepath.Join(d, "b")
	_ = os.WriteFile(a, []byte("x"), 0o644)
	_ = os.WriteFile(b, []byte("x"), 0o644)
	s.TeardownCmds = [][]string{{"/pfctl", "-F"}, {"/launchctl", "bootout", "daemon"}, {"/launchctl", "bootout", "self"}}
	s.TeardownFiles = []string{a, b, filepath.Join(d, "tidak-ada")}
	s.TeardownDelay = time.Millisecond
	var filesGoneAtLast bool
	base := s.Run
	s.Run = func(ctx context.Context, name string, args ...string) ([]byte, error) {
		if len(args) == 2 && args[1] == "self" {
			_, e1 := os.Stat(a)
			_, e2 := os.Stat(b)
			filesGoneAtLast = e1 != nil && e2 != nil
		}
		return base(ctx, name, args...)
	}
	if r := s.Do(Request{Op: "uninstall"}); !r.OK {
		t.Fatalf("uninstall: %+v", r)
	}
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		f.mu.Lock()
		n := len(f.calls)
		f.mu.Unlock()
		if n >= 3 {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	if len(f.calls) != 3 || f.calls[0][0] != "/pfctl" || f.calls[2][2] != "self" {
		t.Fatalf("wrong removal order: %v", f.calls)
	}
	if !filesGoneAtLast {
		t.Fatal("the files should be gone before the step that stops the helper itself")
	}
}

func TestUninstallNotConfiguredIsRefusedAndTouchesNothing(t *testing.T) {
	s, f, _ := newServer(t)
	if r := s.Do(Request{Op: "uninstall"}); r.OK || len(f.calls) != 0 {
		t.Fatalf("should be refused without a configuration: %+v %v", r, f.calls)
	}
}
