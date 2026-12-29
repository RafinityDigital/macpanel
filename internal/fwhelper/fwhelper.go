// Package fwhelper is the core of the small root helper for the firewall (pf): it takes commands to block/allow ports over a Unix socket.
//
// Security model (deliberately narrow):
//   - Only four operations: status, set (one port), confirm, uninstall (removes the helper and all rules). No shell, no arguments from the client to other
//     processes; the commands it runs (loader, pfctl, launchctl) have a fixed path and fixed arguments.
//   - A client is only valid when its socket belongs to the allowed user (LOCAL_PEERCRED check) and the socket file has mode 0600.
//   - Ports are verified strictly; ports that could lock the owner out are protected; at most 50 rules.
//   - Risky changes can get an automatic rollback (revert_after): if they are not confirmed, the old rules are restored.
//
// The helper only writes the port list (a file owned by root) and then calls the root-owned loader with --once; the loader renders the pf anchor.
package fwhelper

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

// Version goes up when the protocol changes; lab compares it and asks for a reinstall when it differs.
const Version = 1

const (
	ModeTailnet = "tailnet" // block from the LAN, the tailnet is still allowed
	ModeNone    = "none"    // block completely, loopback only
	ModeRemove  = "remove"  // remove the rule
	MaxPorts    = 50
	MaxRevert   = 600
	maxRequest  = 1024
	ioTimeout   = 10 * time.Second
	applyTimout = 25 * time.Second
)

// ProtectedAny: must not be blocked in any mode. ProtectedNone: must not be blocked completely (only from the LAN).
var (
	ProtectedAny  = map[int]string{22: "SSH: akses darurat ke mesin ini"}
	ProtectedNone = map[int]string{
		53:    "DNS situs .lab",
		80:    "nginx (situs dan panel)",
		443:   "nginx (situs dan panel)",
		9100:  "panel",
		9101:  "webhook panel",
		41641: "Tailscale",
	}
)

type Rule struct {
	Port int    `json:"port"`
	Mode string `json:"mode"`
}

type Request struct {
	Op          string `json:"op"`
	Port        int    `json:"port,omitempty"`
	Mode        string `json:"mode,omitempty"`
	RevertAfter int    `json:"revert_after,omitempty"`
}

type Pending struct {
	Until int64  `json:"until"`
	Prev  string `json:"prev"`
}

type Response struct {
	OK        bool     `json:"ok"`
	Error     string   `json:"error,omitempty"`
	Version   int      `json:"version"`
	Ports     []Rule   `json:"ports"`
	Active    []int    `json:"active"`
	PFEnabled bool     `json:"pf_enabled"`
	Pending   *Pending `json:"pending,omitempty"`
}

// RunFunc runs a program with a fixed path. Replaced in tests.
type RunFunc func(ctx context.Context, name string, args ...string) ([]byte, error)

type Server struct {
	PortsFile   string
	PendingFile string
	Loader      string
	Pfctl       string
	Anchor      string
	AllowUID    int // < 0: not checked (only for tests)
	// Removal: FIXED commands and files, filled in by main (not from the client). The last step stops the helper itself.
	TeardownCmds  [][]string
	TeardownFiles []string
	TeardownDelay time.Duration
	Run           RunFunc
	Now           func() time.Time
	mu            sync.Mutex
}

func (s *Server) now() time.Time {
	if s.Now != nil {
		return s.Now()
	}
	return time.Now()
}

var (
	reHead  = regexp.MustCompile(`^#`)
	reRule  = regexp.MustCompile(`block drop in quick proto tcp .* port (?:= )?([0-9]+)\b`)
	errBusy = errors.New("perubahan lain sedang berjalan")
)

// ParsePorts reads the port list. A line that is not recognized = an error: a security file must not be guessed at.
func ParsePorts(text string) (map[int]string, error) {
	out := map[int]string{}
	for n, raw := range strings.Split(text, "\n") {
		line := strings.TrimSpace(raw)
		if line == "" || reHead.MatchString(line) {
			continue
		}
		f := strings.Fields(line)
		if len(f) != 2 {
			return nil, fmt.Errorf("daftar port baris %d tidak valid", n+1)
		}
		p, err := strconv.Atoi(f[0])
		if err != nil || p < 1 || p > 65535 || (f[1] != ModeTailnet && f[1] != ModeNone) {
			return nil, fmt.Errorf("daftar port baris %d tidak valid", n+1)
		}
		out[p] = f[1]
	}
	return out, nil
}

func RenderPorts(m map[int]string) string {
	keys := make([]int, 0, len(m))
	for p := range m {
		keys = append(keys, p)
	}
	sort.Ints(keys)
	var b strings.Builder
	b.WriteString("# Managed by `macpanel firewall` and the firewall helper. Format: port mode (tailnet = still open to the tailnet, none = loopback only).\n")
	for _, p := range keys {
		fmt.Fprintf(&b, "%d %s\n", p, m[p])
	}
	return b.String()
}

// Validate checks a set request before any file is touched.
func Validate(port int, mode string, existing int) error {
	if port < 1 || port > 65535 {
		return errors.New("port harus 1-65535")
	}
	switch mode {
	case ModeTailnet, ModeNone, ModeRemove:
	default:
		return errors.New("mode harus tailnet, none, atau remove")
	}
	if why, ok := ProtectedAny[port]; ok && mode != ModeRemove {
		return fmt.Errorf("port %d dilindungi: %s", port, why)
	}
	if why, ok := ProtectedNone[port]; ok && mode == ModeNone {
		return fmt.Errorf("port %d tidak boleh diblokir total: %s (boleh diblokir hanya dari LAN)", port, why)
	}
	if mode != ModeRemove && existing >= MaxPorts {
		return fmt.Errorf("maksimal %d aturan", MaxPorts)
	}
	return nil
}

func (s *Server) readPorts() (map[int]string, string, error) {
	b, err := os.ReadFile(s.PortsFile)
	if errors.Is(err, os.ErrNotExist) {
		return map[int]string{}, "", nil
	}
	if err != nil {
		return nil, "", err
	}
	if len(b) > 20000 {
		return nil, "", errors.New("daftar port terlalu besar")
	}
	m, err := ParsePorts(string(b))
	return m, string(b), err
}

func (s *Server) writeFile(path, text string) error {
	tmp := path + ".new"
	if err := os.WriteFile(tmp, []byte(text), 0o644); err != nil {
		return err
	}
	if err := os.Chmod(tmp, 0o644); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

func (s *Server) loadPending() *Pending {
	b, err := os.ReadFile(s.PendingFile)
	if err != nil {
		return nil
	}
	var p Pending
	if json.Unmarshal(b, &p) != nil {
		return nil
	}
	return &p
}

func (s *Server) apply() error {
	ctx, cancel := context.WithTimeout(context.Background(), applyTimout)
	defer cancel()
	if out, err := s.Run(ctx, s.Loader, "--once"); err != nil {
		return fmt.Errorf("loader gagal: %s", strings.TrimSpace(string(out)))
	}
	return nil
}

// restore puts the port list back to the previous text and reloads the rules.
func (s *Server) restore(prev string) error {
	if err := s.writeFile(s.PortsFile, prev); err != nil {
		return err
	}
	_ = os.Remove(s.PendingFile)
	return s.apply()
}

func (s *Server) status(resp *Response) {
	resp.Version = Version
	m, _, err := s.readPorts()
	if err != nil {
		resp.Error = err.Error()
	}
	resp.Ports = []Rule{}
	keys := make([]int, 0, len(m))
	for p := range m {
		keys = append(keys, p)
	}
	sort.Ints(keys)
	for _, p := range keys {
		resp.Ports = append(resp.Ports, Rule{Port: p, Mode: m[p]})
	}
	resp.Active = []int{}
	ctx, cancel := context.WithTimeout(context.Background(), ioTimeout)
	defer cancel()
	if out, err := s.Run(ctx, s.Pfctl, "-a", s.Anchor, "-s", "rules"); err == nil {
		seen := map[int]bool{}
		for _, ln := range strings.Split(string(out), "\n") {
			if mm := reRule.FindStringSubmatch(ln); mm != nil {
				if p, _ := strconv.Atoi(mm[1]); p > 0 && !seen[p] {
					seen[p] = true
					resp.Active = append(resp.Active, p)
				}
			}
		}
		sort.Ints(resp.Active)
	}
	if out, err := s.Run(ctx, s.Pfctl, "-s", "info"); err == nil {
		resp.PFEnabled = strings.Contains(string(out), "Status: Enabled")
	}
	resp.Pending = s.loadPending()
}

// Do runs one request. One change at a time.
func (s *Server) Do(req Request) Response {
	if !s.mu.TryLock() {
		return Response{Version: Version, Error: errBusy.Error()}
	}
	defer s.mu.Unlock()
	resp := Response{Version: Version}
	switch req.Op {
	case "status":
		s.status(&resp)
		resp.OK = resp.Error == ""
	case "set":
		m, prev, err := s.readPorts()
		if err != nil {
			resp.Error = err.Error()
			break
		}
		if err := Validate(req.Port, req.Mode, len(m)); err != nil {
			resp.Error = err.Error()
			break
		}
		if req.RevertAfter < 0 || req.RevertAfter > MaxRevert {
			resp.Error = fmt.Sprintf("revert_after 0-%d detik", MaxRevert)
			break
		}
		if req.Mode == ModeRemove {
			if _, ok := m[req.Port]; !ok {
				resp.Error = fmt.Sprintf("port %d tidak ada di daftar aturan", req.Port)
				break
			}
			delete(m, req.Port)
		} else {
			m[req.Port] = req.Mode
		}
		base := prev
		if p := s.loadPending(); p != nil {
			base = p.Prev // chained changes: restore the state from BEFORE this chain
		}
		if req.RevertAfter > 0 {
			pb, _ := json.Marshal(Pending{Until: s.now().Add(time.Duration(req.RevertAfter) * time.Second).Unix(), Prev: base})
			if err := s.writeFile(s.PendingFile, string(pb)); err != nil {
				resp.Error = "tidak bisa menyimpan catatan pengembalian: " + err.Error()
				break
			}
		}
		if err := s.writeFile(s.PortsFile, RenderPorts(m)); err != nil {
			_ = os.Remove(s.PendingFile)
			resp.Error = err.Error()
			break
		}
		if err := s.apply(); err != nil {
			if rerr := s.restore(base); rerr != nil {
				resp.Error = err.Error() + "; pemulihan juga gagal: " + rerr.Error()
			} else {
				resp.Error = err.Error() + " (aturan lama dipulihkan)"
			}
			break
		}
		s.status(&resp)
		resp.OK = true
	case "confirm":
		if s.loadPending() == nil {
			resp.Error = "tidak ada perubahan yang menunggu konfirmasi"
			break
		}
		_ = os.Remove(s.PendingFile)
		s.status(&resp)
		resp.OK = true
	case "uninstall":
		if len(s.TeardownCmds) == 0 {
			resp.Error = "penghapusan tidak dikonfigurasi"
			break
		}
		go s.teardown() // after the response has been sent: the helper stops itself in the last step
		resp.OK = true
	default:
		resp.Error = "operasi tidak dikenal"
	}
	return resp
}

// teardown runs the fixed commands (order: flush the rules, unload the daemon, ..., unload the helper itself) and deletes the files. The files are deleted
// before the last step, because the last step stops this process.
func (s *Server) teardown() {
	d := s.TeardownDelay
	if d == 0 {
		d = time.Second
	}
	time.Sleep(d)
	ctx, cancel := context.WithTimeout(context.Background(), applyTimout)
	defer cancel()
	last := len(s.TeardownCmds) - 1
	for i, c := range s.TeardownCmds {
		if i == last {
			for _, f := range s.TeardownFiles {
				_ = os.Remove(f)
			}
			_ = os.Remove(s.PendingFile)
		}
		_, _ = s.Run(ctx, c[0], c[1:]...)
	}
}

// Tick rolls back a change that was not confirmed within its time limit. Called at regular intervals and at startup.
func (s *Server) Tick() {
	if !s.mu.TryLock() {
		return
	}
	defer s.mu.Unlock()
	p := s.loadPending()
	if p == nil || s.now().Unix() < p.Until {
		return
	}
	_ = s.restore(p.Prev)
}

// Handle serves one connection: one JSON request, one JSON response.
func (s *Server) Handle(c net.Conn, peerUID func(net.Conn) (int, error)) {
	defer c.Close()
	_ = c.SetDeadline(time.Now().Add(ioTimeout))
	write := func(r Response) { _ = json.NewEncoder(c).Encode(r) }
	if s.AllowUID >= 0 {
		uid, err := peerUID(c)
		if err != nil || uid != s.AllowUID {
			write(Response{Version: Version, Error: "tidak diizinkan"})
			return
		}
	}
	line, err := bufio.NewReader(io.LimitReader(c, maxRequest+1)).ReadBytes('\n') // without a limit, a client could fill the memory of this root process
	if len(line) > maxRequest || (err != nil && len(line) == 0) {
		write(Response{Version: Version, Error: "permintaan tidak valid"})
		return
	}
	var req Request
	dec := json.NewDecoder(strings.NewReader(string(line)))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&req); err != nil {
		write(Response{Version: Version, Error: "permintaan tidak valid"})
		return
	}
	write(s.Do(req))
}

// SocketDir makes sure that the socket folder exists. Used by main.
func SocketDir(path string) error { return os.MkdirAll(filepath.Dir(path), 0o755) }
