// Package inspect looks at what visitors send to a public site: forms, JSON, files, cookies and addresses. It is `panel inspect`, a process of its own.
//
// Security model:
//   - It reads the input of strangers, so it knows next to nothing: no database, no settings of the panel, and no other package of MacPanel (internal/archtest).
//     `macpanel` starts it in a closed box that only lets it reach its settings, its log and the folder of its sockets. The only keys it has are those of the check
//     pages (pass.go). They are new each time one is switched on, and all that somebody could do with one is get past that page.
//   - Nothing passes through it. nginx sends a copy (log.sock) or asks for a verdict (ask.sock) and serves the site itself, so a site stays open when this process is
//     gone, too slow or wrong.
//   - What was sent is never written down, not even in an error: the log has names, numbers and the page. The engine gets no text from the settings either, only
//     numbers and names through its functions.
//   - Memory, time and the number of requests at once are limited, and a request that does not fit in passes with a note.
//
// The rules are the OWASP Core Rule Set, run by Coraza (engine.go). nginx overwrites the headers X-Mp-Site, X-Mp-Id, X-Mp-Ip and X-Mp-Https in every request.
package inspect

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"runtime/debug"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const (
	atOnce    = 4 // requests that are looked at at the same time
	copies    = 2 // of those, how many may be copies: a busy site that only logs must not take the places of one that blocks
	waiting   = 64
	patience  = time.Second // how long a visitor waits for a place
	lastWords = 3 * time.Second
	seenIDs   = 1024
	memory    = 100 << 20
	collectAt = 50
)

// Options are the arguments of `panel inspect`.
type Options struct {
	Config string // the settings, written by macpanel
	Log    string // one JSON line for every request that a rule matched, or that was not looked at
	Run    string // the folder for log.sock, ask.sock, status.sock and pass.sock, for this user only
}

type rules struct {
	config
	engines map[string]*engine
	gates   map[string]*gate
	sum     string // of the settings, so that macpanel can see that they are in use
}

type service struct {
	started  int64
	now      func() time.Time
	journal  *journal
	places   chan struct{}
	queue    chan *copied
	waits    chan struct{} // one for each copy that is held in memory, from before its body is read
	guests   chan struct{} // one for each connection to pass.sock
	twice    recent
	rules    atomic.Pointer[rules]
	problem  atomic.Pointer[string] // with the settings
	crashed  atomic.Bool
	patience time.Duration
	extra    []string // rules for the tests

	checked, blocked, would, dropped, unknown atomic.Int64
	skips                                     map[string]*atomic.Int64
}

// copied is a request from log.sock that waits for its turn.
type copied struct {
	r    *http.Request
	body io.Reader
	size int64
}

// Run serves the four sockets until ctx ends. A value from reload makes it read the settings again.
func Run(ctx context.Context, o Options, reload <-chan os.Signal) error {
	debug.SetMemoryLimit(memory)
	debug.SetGCPercent(collectAt)
	s, err := newService(o)
	if err != nil {
		return err
	}
	return s.run(ctx, o, reload)
}

func newService(o Options, extra ...string) (*service, error) {
	st, err := os.Stat(o.Run)
	if err != nil || !st.IsDir() {
		return nil, fmt.Errorf("%s is not a folder", o.Run)
	}
	if st.Mode().Perm()&0o077 != 0 {
		return nil, fmt.Errorf("%s can be opened by other accounts of this Mac", o.Run)
	}
	// The engine is built without temporary files (scripts/build.sh). A build without that setting writes uploads to disk for a moment: then only here.
	if err := os.Setenv("TMPDIR", o.Run); err != nil {
		return nil, err
	}
	j, err := openJournal(o.Log)
	if err != nil {
		return nil, err
	}
	s := &service{
		started: time.Now().Unix(), now: time.Now, journal: j, patience: patience, extra: extra,
		places: make(chan struct{}, atOnce), queue: make(chan *copied, waiting), waits: make(chan struct{}, waiting), guests: make(chan struct{}, inside),
		skips: map[string]*atomic.Int64{tooBig: {}, fields: {}, busy: {}, encoded: {}},
	}
	s.rules.Store(&rules{config: config{Limit: MaxBody}})
	s.load(o.Config)
	return s, nil
}

func (s *service) run(ctx context.Context, o Options, reload <-chan os.Signal) error {
	defer func() { _ = s.journal.f.Close() }()
	quiet := log.New(io.Discard, "", 0) // net/http quotes broken requests
	var servers []*http.Server
	var sockets []*socket
	failed := make(chan error, 4)
	defer func() {
		for _, k := range sockets {
			k.remove()
		}
	}()
	for name, h := range map[string]http.HandlerFunc{"log.sock": s.copy, "ask.sock": s.ask, "status.sock": s.status, passSock: s.pass} {
		k, err := listen(filepath.Join(o.Run, name))
		if err != nil {
			return err
		}
		sockets = append(sockets, k)
		srv := &http.Server{Handler: h, ErrorLog: quiet, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 20 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: 128 << 10}
		servers = append(servers, srv)
		var l net.Listener = k
		if name == passSock {
			l = crowd{k, s.guests}
			srv.SetKeepAlivesEnabled(false) // nginx would hold the places with connections that it keeps for later
		}
		go func() { failed <- srv.Serve(l) }()
	}
	for range copies {
		go s.work()
	}

	var err error
	for done := false; !done; {
		select {
		case <-ctx.Done():
			done = true
		case err = <-failed:
			done = true
		case <-reload:
			s.load(o.Config)
		}
	}

	// Answer who is waiting, look at the copies that are here already, and go.
	end, stop := context.WithTimeout(context.Background(), lastWords)
	defer stop()
	for _, srv := range servers {
		_ = srv.Shutdown(end)
	}
	for range waiting { // whoever holds all of these knows that no copy is left
		select {
		case s.waits <- struct{}{}:
		case <-end.Done():
			return err
		}
	}
	close(s.queue)
	return err
}

// load reads the settings. When they cannot be used, those of before stay, and the status says what is wrong.
func (s *service) load(path string) {
	was := s.rules.Load()
	next, err := s.prepare(path, was)
	if err != nil {
		text := err.Error()
		s.problem.Store(&text)
		return
	}
	s.rules.Store(next)
	s.problem.Store(nil)
	s.crashed.Store(false)
	for name, e := range was.engines {
		if next.engines[name] != e {
			e.close()
		}
	}
}

func (s *service) prepare(path string, was *rules) (*rules, error) {
	c, raw, err := readConfig(path)
	if err != nil {
		return nil, err
	}
	sum := sha256.Sum256(raw)
	next := &rules{config: c, engines: map[string]*engine{}, gates: gatesOf(c.Pass, was.gates), sum: hex.EncodeToString(sum[:])}
	for _, x := range c.Sites {
		if next.engines[x.Profile] != nil {
			continue
		}
		if e := was.engines[x.Profile]; e != nil {
			next.engines[x.Profile] = e
		} else if next.engines[x.Profile], err = newEngine(x.Profile, s.extra...); err != nil {
			return nil, errors.New("the rules cannot be loaded")
		}
	}
	return next, nil
}

// socket is a listener that takes its file away at the end, if that is still its own: a successor may have put a new one there.
type socket struct {
	net.Listener
	path string
	file os.FileInfo
}

func listen(path string) (*socket, error) {
	switch st, err := os.Lstat(path); {
	case err == nil && st.Mode()&os.ModeSocket == 0:
		return nil, fmt.Errorf("%s is in the way and is not a socket", path)
	case err == nil:
		if err := os.Remove(path); err != nil {
			return nil, err
		}
	case !errors.Is(err, os.ErrNotExist):
		return nil, err
	}
	l, err := net.Listen("unix", path)
	if err != nil {
		return nil, err
	}
	l.(*net.UnixListener).SetUnlinkOnClose(false)
	if err := os.Chmod(path, 0o600); err != nil { // nobody else gets into the folder in between
		_ = l.Close()
		return nil, err
	}
	st, err := os.Lstat(path)
	if err != nil {
		_ = l.Close()
		return nil, err
	}
	return &socket{l, path, st}, nil
}

func (k *socket) remove() {
	_ = k.Close()
	if st, err := os.Lstat(k.path); err == nil && os.SameFile(st, k.file) {
		_ = os.Remove(k.path)
	}
}

// ask answers nginx, which holds the request of a visitor: 403, or the name of the place where nginx goes on with it.
func (s *service) ask(w http.ResponseWriter, r *http.Request) {
	if s.refused(r) {
		answer(w, r, http.StatusForbidden)
		return
	}
	w.Header().Set("X-Accel-Redirect", "@mp_site")
	answer(w, r, http.StatusOK)
}

// answer sends the answer at once and then lets the rest of the body come in, which nobody looks at. Without that nginx gets a broken connection in the middle of a
// large upload, and writes an error in its log.
func answer(w http.ResponseWriter, r *http.Request, code int) {
	c := http.NewResponseController(w)
	_ = c.EnableFullDuplex()
	w.WriteHeader(code)
	_ = c.Flush()
	_, _ = io.Copy(io.Discard, r.Body)
}

func (s *service) refused(r *http.Request) bool {
	now := s.rules.Load()
	x, ok := now.Sites[r.Header.Get("X-Mp-Site")]
	if !ok {
		s.unknown.Add(1)
		return false
	}
	select {
	case s.places <- struct{}{}:
	default:
		late := time.NewTimer(s.patience)
		defer late.Stop()
		select {
		case s.places <- struct{}{}:
		case <-late.C:
			s.skip(r, busy)
			return false
		case <-r.Context().Done():
			return false
		}
	}
	defer func() { <-s.places }()
	return s.look(now, x, r, r.Body, r.ContentLength, blocked)
}

// copy takes the copy of a request and answers before anything is looked at. nginx throws the answer away.
func (s *service) copy(w http.ResponseWriter, r *http.Request) {
	defer answer(w, r, http.StatusNoContent)
	now := s.rules.Load()
	if _, ok := now.Sites[r.Header.Get("X-Mp-Site")]; !ok {
		s.unknown.Add(1)
		return
	}
	if s.twice.seen(requestID(r)) { // an index page is copied twice, before and after nginx finds its file
		return
	}
	select {
	case s.waits <- struct{}{}:
	default:
		s.dropped.Add(1)
		return
	}
	c := &copied{r: r.WithContext(context.Background()), size: r.ContentLength}
	if r.ContentLength <= now.Limit {
		b, err := io.ReadAll(io.LimitReader(r.Body, now.Limit+1))
		if err != nil { // the visitor is gone
			<-s.waits
			return
		}
		c.body, c.size = strings.NewReader(string(b)), int64(len(b))
	}
	s.queue <- c // never full: there are as many places in waits
}

func (s *service) work() {
	for c := range s.queue {
		now := s.rules.Load()
		if x, ok := now.Sites[c.r.Header.Get("X-Mp-Site")]; ok {
			s.places <- struct{}{}
			s.look(now, x, c.r, c.body, c.size, would)
			<-s.places
		}
		<-s.waits
	}
}

// look decides about one request, counts it and writes it down. refusal is the word for one that scores too high; the answer is whether this one did.
func (s *service) look(now *rules, x site, r *http.Request, from io.Reader, size int64, refusal string) (refuse bool) {
	defer func() {
		// Whatever a stranger finds to break the engine with must not close the site. What he sent may be in the message, so it goes nowhere.
		if recover() != nil {
			s.crashed.Store(true)
			refuse = false
		}
	}()
	allowed, open := x.allowed(page(r))
	var body []byte
	if size != 0 {
		if e := strings.TrimSpace(r.Header.Get("Content-Encoding")); e != "" && !strings.EqualFold(e, "identity") {
			s.skip(r, encoded)
			return false
		}
		if open {
			if size > now.Limit {
				s.skip(r, tooBig)
				return false
			}
			var err error
			if body, err = io.ReadAll(io.LimitReader(from, now.Limit+1)); err != nil {
				return false // the visitor is gone
			}
			if int64(len(body)) > now.Limit {
				s.skip(r, tooBig)
				return false
			}
		}
	}
	v, err := now.engines[x.Profile].inspect(r, visitor(r), body, allowed)
	switch {
	case err != nil:
		s.crashed.Store(true)
		return false
	case v.tooMany:
		s.skip(r, fields)
		return false
	}
	s.checked.Add(1)
	if r.Context().Err() != nil { // nginx did not wait for the answer, so the request went on to the site
		refusal = would
	}
	word := logged
	if v.refuse() {
		word = refusal
		if refusal == blocked {
			s.blocked.Add(1)
		} else {
			s.would.Add(1)
		}
	}
	if len(v.hits) > 0 {
		s.write(r, word, "", v)
	}
	return word == blocked
}

func (s *service) skip(r *http.Request, why string) {
	s.skips[why].Add(1)
	s.write(r, skipped, why, verdict{})
}

func (s *service) write(r *http.Request, word, why string, v verdict) {
	s.journal.write(record{
		T: s.now().Unix(), Site: r.Header.Get("X-Mp-Site"), ID: requestID(r), IP: visitor(r), Method: method(r), Page: shown(page(r)),
		Verdict: word, Score: v.score, Why: why, Rules: v.hits,
	})
}

func (s *service) status(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet || r.URL.Path != "/" {
		http.NotFound(w, r)
		return
	}
	engine, crs := versions()
	problem := ""
	switch p := s.problem.Load(); {
	case p != nil:
		problem = *p
	case s.journal.broken():
		problem = "the log cannot be written"
	case s.crashed.Load():
		problem = "the engine failed on a request"
	}
	now := s.rules.Load()
	gates := map[string]map[string]int64{}
	for name, g := range now.gates {
		gates[name] = map[string]int64{"asked": g.asked.Load(), "passed": g.passed.Load()}
	}
	skips := map[string]int64{}
	for why, n := range s.skips {
		skips[why] = n.Load()
	}
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{
		"v": 1, "started": s.started, "config": now.sum, "error": problem, "crs": crs, "engine": engine,
		"checked": s.checked.Load(), "blocked": s.blocked.Load(), "would": s.would.Load(),
		"skipped": skips, "dropped": s.dropped.Load(), "unknown": s.unknown.Load(), "pass": gates,
	})
}

// recent remembers the last requests by their number.
type recent struct {
	mu   sync.Mutex
	ids  map[string]bool
	ring [seenIDs]string
	next int
}

// seen: whether this number was here before. A request without one is always new.
func (m *recent) seen(id string) bool {
	if id == "" {
		return false
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.ids[id] {
		return true
	}
	if m.ids == nil {
		m.ids = map[string]bool{}
	}
	delete(m.ids, m.ring[m.next])
	m.ids[id], m.ring[m.next] = true, id
	m.next = (m.next + 1) % seenIDs
	return false
}
