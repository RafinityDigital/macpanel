package inspect

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"
)

const settings = `{"v":1,"limit":131072,"sites":{"toko":{"profile":"common","allow":[{"rule":942001,"page":"/tulisan/simpan","field":"isi"},{"rule":0,"page":"/hook/*","field":""}]}}}`

// box is a running process with a folder of its own.
type box struct {
	t      *testing.T
	dir    string
	s      *service
	client map[string]*http.Client
	reload chan os.Signal
	ended  chan error
	stop   func()
	over   bool // it ended, and holds all places for copies
}

func folder(t *testing.T) string {
	t.Helper()
	dir, err := os.MkdirTemp("", "in") // t.TempDir is too long for a socket on macOS
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = os.RemoveAll(dir) })
	return dir
}

func options(dir string) Options {
	return Options{Config: filepath.Join(dir, "c.json"), Log: filepath.Join(dir, "log"), Run: dir}
}

// start begins with these settings. The engines are those of the other tests, because loading one takes a while.
func start(t *testing.T, config string, change ...func(*service)) *box {
	t.Helper()
	b := &box{t: t, dir: folder(t), client: map[string]*http.Client{}, reload: make(chan os.Signal, 1), ended: make(chan error, 1)}
	b.configure(config)
	t.Setenv("TMPDIR", os.Getenv("TMPDIR")) // newService changes it
	o := options(b.dir)
	s, err := newService(Options{Config: filepath.Join(b.dir, "none"), Log: o.Log, Run: o.Run}, markers...)
	if err != nil {
		t.Fatal(err)
	}
	s.rules.Store(&rules{config: config0, engines: map[string]*engine{"common": engineOf(t, "common"), "wordpress": engineOf(t, "wordpress")}})
	s.load(o.Config)
	for _, f := range change {
		f(s)
	}
	b.s = s
	ctx, stop := context.WithCancel(context.Background())
	b.stop = stop
	go func() { b.ended <- s.run(ctx, o, b.reload) }()
	t.Cleanup(func() {
		stop()
		select {
		case <-b.ended:
		case <-time.After(10 * time.Second):
			t.Error("it does not end")
		}
	})
	for _, name := range []string{"log", "ask", "status", "pass"} {
		path := filepath.Join(b.dir, name+".sock")
		b.client[name] = &http.Client{Transport: &http.Transport{DisableKeepAlives: true, DisableCompression: true, DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
			var d net.Dialer
			return d.DialContext(ctx, "unix", path)
		}}}
		b.until(name+".sock", func() bool { c, err := net.Dial("unix", path); return err == nil && c.Close() == nil })
	}
	return b
}

var config0 = config{Limit: MaxBody}

func (b *box) configure(config string) {
	b.t.Helper()
	if err := os.WriteFile(options(b.dir).Config, []byte(config), 0o600); err != nil {
		b.t.Fatal(err)
	}
}

func (b *box) until(what string, ok func() bool) {
	b.t.Helper()
	for end := time.Now().Add(2 * time.Minute); !ok(); time.Sleep(5 * time.Millisecond) { // with -race the engine is 15 times slower
		if time.Now().After(end) {
			b.t.Fatalf("waited too long for %s", what)
		}
	}
}

// send gives a request to a socket as nginx does, and returns the status and where nginx goes on.
func (b *box) send(socket string, r *http.Request) (int, string) {
	b.t.Helper()
	u, err := url.Parse("http://nginx" + r.RequestURI)
	if err != nil {
		b.t.Fatal(err)
	}
	out := &http.Request{Method: r.Method, URL: u, Host: r.Host, Header: r.Header.Clone(), Body: r.Body, ContentLength: r.ContentLength}
	if out.Header.Get("X-Mp-Site") == "" {
		out.Header.Set("X-Mp-Site", "toko")
	}
	out.Header.Set("X-Mp-Ip", "203.0.113.7")
	a, err := b.client[socket].Do(out)
	if err != nil {
		b.t.Error(err)
		return 0, ""
	}
	defer a.Body.Close()
	if body, _ := io.ReadAll(a.Body); len(body) > 0 {
		b.t.Errorf("%s answers with a text: %.100s", socket, body)
	}
	return a.StatusCode, a.Header.Get("X-Accel-Redirect")
}

func (b *box) passes(r *http.Request) bool {
	b.t.Helper()
	switch code, to := b.send("ask", r); {
	case code == 200 && to == "@mp_site":
		return true
	case code != 403 || to != "":
		b.t.Errorf("%d %q is no answer that nginx knows", code, to)
	}
	return false
}

// lines are those of the log, after the copies that are waiting have been looked at.
func (b *box) lines() []record {
	b.t.Helper()
	b.until("the copies", func() bool { n := len(b.s.waits); return n == 0 || n == waiting && b.over })
	raw, err := os.ReadFile(options(b.dir).Log)
	if err != nil {
		b.t.Fatal(err)
	}
	var out []record
	for line := range strings.Lines(string(raw)) {
		var r record
		if err := json.Unmarshal([]byte(line), &r); err != nil {
			b.t.Fatalf("%v in %q", err, line)
		}
		out = append(out, r)
	}
	return out
}

func (b *box) verdicts() string {
	b.t.Helper()
	var out []string
	for _, r := range b.lines() {
		out = append(out, strings.TrimSuffix(r.Verdict+"/"+r.Why, "/"))
	}
	return strings.Join(out, " ")
}

type state struct {
	V, Started                                int64
	Config, Error, Crs, Engine                string
	Checked, Blocked, Would, Dropped, Unknown int64
	Skipped                                   map[string]int64
	Pass                                      map[string]counted
}

type counted struct{ Asked, Passed int64 }

func (b *box) status() (s state) {
	b.t.Helper()
	a, err := b.client["status"].Get("http://macpanel/")
	if err != nil {
		b.t.Fatal(err)
	}
	defer a.Body.Close()
	if err := json.NewDecoder(a.Body).Decode(&s); err != nil {
		b.t.Fatal(err)
	}
	return s
}

func bad(id string) *http.Request {
	return request("POST", "/kontak?x=1", form, "isi="+marker, "X-Mp-Id", id)
}

func small() *http.Request { return request("POST", "/kontak", form, "isi=tanda-kecil") }

func TestAskingForAVerdict(t *testing.T) {
	b := start(t, settings)
	if !b.passes(request("GET", "/", "", "")) || !b.passes(small()) || b.passes(bad("a1")) {
		t.Fatal("wrong answer")
	}
	other := bad("a2")
	other.Header.Set("X-Mp-Site", "lain")
	if !b.passes(other) {
		t.Error("a site that is not in the settings must stay open")
	}
	got := b.lines()
	want := []record{
		{Site: "toko", IP: "203.0.113.7", Method: "POST", Page: "/kontak", Verdict: "log", Score: 2, Rules: []hit{{942002, "sqli", []string{"isi"}, 2, false}}},
		{Site: "toko", ID: "a1", IP: "203.0.113.7", Method: "POST", Page: "/kontak", Verdict: "block", Score: 9, Rules: []hit{{942001, "sqli", []string{"isi"}, 5, false}, {942003, "sqli", []string{"isi"}, 2, false}}},
	}
	for i := range got {
		if age := time.Now().Unix() - got[i].T; age < 0 || age > 60 {
			t.Errorf("time %d", got[i].T)
		}
		got[i].T = 0
	}
	if !reflect.DeepEqual(got, want) {
		t.Errorf("%+v", got)
	}
	if s := b.status(); s.Checked != 3 || s.Blocked != 1 || s.Would != 0 || s.Unknown != 1 {
		t.Errorf("%+v", s)
	}
}

func TestACopyIsLookedAtAfterTheAnswer(t *testing.T) {
	b := start(t, settings)
	for range cap(b.s.places) { // nobody can look at anything
		b.s.places <- struct{}{}
	}
	for _, r := range []*http.Request{bad("b1"), small(), request("GET", "/", "", "")} {
		if code, to := b.send("log", r); code != 204 || to != "" {
			t.Fatalf("%d %q", code, to)
		}
	}
	other := bad("b2")
	other.Header.Set("X-Mp-Site", "lain")
	b.send("log", other)
	if s := b.status(); s.Checked != 0 || s.Unknown != 1 {
		t.Fatalf("%+v", s)
	}
	for range cap(b.s.places) {
		<-b.s.places
	}
	if got := strings.Fields(b.verdicts()); len(got) != 2 || !slices.Contains(got, "would") || !slices.Contains(got, "log") {
		t.Errorf("%v", got)
	}
	if s := b.status(); s.Checked != 3 || s.Blocked != 0 || s.Would != 1 || s.Dropped != 0 {
		t.Errorf("%+v", s)
	}
}

func TestTheExceptionsOfASite(t *testing.T) {
	b := start(t, settings)
	for target, pass := range map[string]bool{"/tulisan/simpan": true, "/tulisan/lain": false, "/hook/github": true, "/hook/../masuk": false} {
		if got := b.passes(request("POST", target, form, "isi="+marker)); got != pass {
			t.Errorf("%s: passes %v", target, got)
		}
	}
	if b.passes(request("POST", "/tulisan/simpan", form, "judul="+marker)) {
		t.Error("the exception is for another field")
	}
	if b.passes(request("POST", "/hook/github?a="+marker, form, "a=1")) {
		t.Error("only the body of this page is not looked at, the address is")
	}
}

func TestTheHeadersFromNginxAreNotShownToTheRules(t *testing.T) {
	b := start(t, settings)
	if !b.passes(request("GET", "/", "", "", "X-Mp-Id", marker, "X-Mp-Lain", marker)) {
		t.Error("a header of nginx itself was looked at")
	}
}

// chunked hides how long the body is, as a visitor can.
func chunked(r *http.Request) *http.Request {
	r.Body, r.ContentLength = io.NopCloser(struct{ io.Reader }{r.Body}), -1
	r.Header.Del("Content-Length")
	return r
}

func TestABodyIsLookedAtUpToTheLimit(t *testing.T) {
	b := start(t, settings)
	// What the rule looks for is at the very end. The rest is empty space, because the engine takes long over 128 KB of text, longer with -race.
	body := func(n int) string {
		const start, end = `{"a":1,`, `"isi":"` + marker + `"}`
		return start + strings.Repeat(" ", n-len(start+end)) + end
	}
	send := map[string]func(int) *http.Request{
		"length":  func(n int) *http.Request { return request("POST", "/kontak", jsonT, body(n)) },
		"chunked": func(n int) *http.Request { return chunked(request("POST", "/kontak", jsonT, body(n))) },
	}
	for name, r := range send {
		if b.passes(r(MaxBody)) {
			t.Errorf("%s: %d bytes were not looked at to the end", name, MaxBody)
		}
		if !b.passes(r(MaxBody + 1)) {
			t.Errorf("%s: %d bytes must pass", name, MaxBody+1)
		}
		b.send("log", r(MaxBody))
		b.lines()
		b.send("log", r(MaxBody+1))
		b.lines()
	}
	if got, want := b.verdicts(), strings.TrimSpace(strings.Repeat("block skip/big would skip/big ", 2)); got != want {
		t.Errorf("%s", got)
	}
	if s := b.status(); s.Skipped["big"] != 4 || s.Checked != 4 {
		t.Errorf("%+v", s)
	}
	b.configure(strings.Replace(settings, "131072", "20", 1))
	b.s.load(options(b.dir).Config)
	if !b.passes(request("POST", "/kontak", form, "isi="+marker+"-lebih-panjang")) || b.passes(request("POST", "/kontak", form, "isi="+marker)) {
		t.Error("a smaller limit in the settings is not kept")
	}
}

func TestWhatCannotBeLookedAtPassesWithANote(t *testing.T) {
	b := start(t, settings)
	if !b.passes(request("POST", "/kontak", form, "isi="+marker, "Content-Encoding", "gzip")) {
		t.Error("a compressed body must pass")
	}
	if !b.passes(request("POST", "/kontak", form, "isi="+marker+strings.Repeat("&a=1", 5000))) {
		t.Error("a body with too many fields must pass")
	}
	if !b.passes(request("POST", "/hook/github", form, "isi="+marker, "Content-Encoding", "gzip")) {
		t.Error("a compressed body must pass, also on a page whose body is not looked at")
	}
	if b.passes(request("GET", "/x?isi="+marker, "", "", "Content-Encoding", "gzip")) {
		t.Error("one header is not enough to get past: there is no body here that is compressed")
	}
	if got := b.verdicts(); got != "skip/encoded skip/fields skip/encoded block" {
		t.Errorf("%s", got)
	}
	if s := b.status(); !reflect.DeepEqual(s.Skipped, map[string]int64{"big": 0, "fields": 1, "busy": 0, "encoded": 2}) {
		t.Errorf("%+v", s)
	}
}

func TestTheSecondCopyOfAPageIsNotCounted(t *testing.T) {
	b := start(t, settings)
	for _, id := range []string{"c1", "c1", "c2", "c1", "", ""} {
		b.send("log", bad(id))
	}
	if got := len(b.lines()); got != 4 {
		t.Errorf("%d lines", got)
	}
	for range 2 {
		if b.passes(bad("c1")) {
			t.Error("a verdict is given every time")
		}
	}
	var m recent
	for i := range 3 * seenIDs {
		if m.seen(fmt.Sprint(i)) {
			t.Fatal(i)
		}
	}
	if len(m.ids) != seenIDs || !m.seen(fmt.Sprint(3*seenIDs-1)) || m.seen("0") {
		t.Errorf("%d numbers are kept", len(m.ids))
	}
}

func TestAVisitorDoesNotWaitLong(t *testing.T) {
	b := start(t, settings, func(s *service) { s.patience = 50 * time.Millisecond })
	for range atOnce {
		b.s.places <- struct{}{}
	}
	if !b.passes(bad("d1")) {
		t.Fatal("it must pass when there is no place")
	}
	go func() { time.Sleep(10 * time.Millisecond); <-b.s.places }()
	b.s.patience = 5 * time.Second
	if b.passes(bad("d2")) {
		t.Error("a place that comes free in time is used")
	}
	for range atOnce - 1 {
		<-b.s.places
	}
	if got := b.verdicts(); got != "skip/busy block" {
		t.Errorf("%s", got)
	}
	if patience != time.Second || atOnce != 4 || waiting != 64 {
		t.Error("not what was agreed")
	}
}

// nginx waits two seconds and then lets the request pass. The log must not say that it was refused.
func TestAnAnswerThatCameTooLateIsNoRefusal(t *testing.T) {
	b := start(t, settings)
	gone, leave := context.WithCancel(t.Context())
	leave()
	r := bad("m1")
	r.Header.Set("X-Mp-Site", "toko")
	if b.s.refused(r.WithContext(gone)) {
		t.Error("nobody is there to be refused")
	}
	if got, s := b.verdicts(), b.status(); got != "would" || s.Blocked != 0 || s.Would != 1 {
		t.Errorf("%s %+v", got, s)
	}
}

func TestCopiesThatDoNotFitAreCounted(t *testing.T) {
	b := start(t, settings)
	for range atOnce {
		b.s.places <- struct{}{}
	}
	for i := range waiting + 6 {
		if code, _ := b.send("log", bad(fmt.Sprint("e", i))); code != 204 {
			t.Fatal(code)
		}
	}
	if s := b.status(); s.Dropped != 6 {
		t.Errorf("%+v", s)
	}
	for range atOnce {
		<-b.s.places
	}
	if got := len(b.lines()); got != waiting {
		t.Errorf("%d lines", got)
	}
}

// Sites that only log can fill two of the four places, so the others always have a turn.
func TestCopiesLeaveRoomForThoseWhoWait(t *testing.T) {
	b := start(t, settings)
	slow := request("POST", "/kontak", "text/plain", strings.Repeat("kata biasa, ", 500))
	body, _ := io.ReadAll(slow.Body)
	most := 0
	for i := range 8 {
		r := request("POST", "/kontak", "text/plain", string(body), "X-Mp-Id", fmt.Sprint("f", i))
		b.send("log", r)
	}
	b.until("the copies", func() bool { most = max(most, len(b.s.places)); return len(b.s.waits) == 0 })
	if most > copies {
		t.Errorf("%d copies at once", most)
	}
}

func TestSettingsAreReadAgain(t *testing.T) {
	b := start(t, settings)
	before := b.status()
	if before.Error != "" || len(before.Config) != 64 {
		t.Fatalf("%+v", before)
	}
	again := func(config string) state {
		b.configure(config)
		b.reload <- os.Interrupt
		b.until("the settings", func() bool { return len(b.reload) == 0 })
		var s state
		b.until("the settings", func() bool { s = b.status(); return s.Config != before.Config || s.Error != "" })
		return s
	}
	broken := again(strings.Replace(settings, `"field":"isi"`, `"field":"isi;ARGS"`, 1))
	if broken.Config != before.Config || broken.Error != "sites.toko.allow[0].field" {
		t.Errorf("%+v", broken)
	}
	if b.passes(bad("g1")) {
		t.Error("the settings of before are gone")
	}
	again(strings.Replace(settings, `"toko"`, `"kedai"`, 1))
	b.until("the error to go", func() bool { return b.status().Error == "" })
	if good := b.status(); good.Config == before.Config || !b.passes(bad("g2")) {
		t.Errorf("%+v", good)
	}
}

func TestItStartsWithSettingsThatCannotBeRead(t *testing.T) {
	dir := folder(t)
	t.Setenv("TMPDIR", os.Getenv("TMPDIR"))
	s, err := newService(options(dir))
	if err != nil {
		t.Fatal(err)
	}
	defer s.journal.f.Close()
	if p := s.problem.Load(); p == nil || *p != "the file cannot be read" || s.refused(bad("h1")) || s.unknown.Load() != 1 {
		t.Error("it must run, say what is wrong, and let everything pass")
	}
}

func TestEverythingIsForThisUserOnly(t *testing.T) {
	dir := folder(t)
	if err := os.WriteFile(options(dir).Log, nil, 0o644); err != nil {
		t.Fatal(err)
	}
	t.Setenv("TMPDIR", os.Getenv("TMPDIR"))
	s, err := newService(options(dir))
	if err != nil {
		t.Fatal(err)
	}
	_ = s.journal.f.Close()
	if st, _ := os.Stat(options(dir).Log); st.Mode().Perm() != 0o600 {
		t.Errorf("log: %v", st.Mode())
	}
	if err := os.Chmod(dir, 0o755); err != nil { //nolint:gosec // that is what is refused
		t.Fatal(err)
	}
	if _, err := newService(options(dir)); err == nil {
		t.Error("a folder that is open to others must be refused")
	}
	b := start(t, settings)
	for _, name := range []string{"log.sock", "ask.sock", "status.sock", "pass.sock"} {
		if st, err := os.Stat(filepath.Join(b.dir, name)); err != nil || st.Mode().Perm() != 0o600 || st.Mode()&os.ModeSocket == 0 {
			t.Errorf("%s: %v %v", name, st, err)
		}
	}
}

func TestSocketsAreTakenAwayAtTheEnd(t *testing.T) {
	b := start(t, settings)
	for range atOnce {
		b.s.places <- struct{}{}
	}
	b.send("log", bad("i1"))
	b.stop()
	time.Sleep(20 * time.Millisecond)
	for range atOnce {
		<-b.s.places
	}
	if err := <-b.ended; err != nil {
		t.Error(err)
	}
	b.ended <- nil // for the cleanup
	b.over = true
	left, _ := filepath.Glob(filepath.Join(b.dir, "*.sock"))
	if len(left) != 0 {
		t.Errorf("left behind: %v", left)
	}
	if got := b.verdicts(); got != "would" {
		t.Errorf("a copy that was here already is lost: %q", got)
	}
}

func TestOnlyASocketIsReplaced(t *testing.T) {
	dir := folder(t)
	path := filepath.Join(dir, "a.sock")
	old, err := listen(path)
	if err != nil {
		t.Fatal(err)
	}
	k, err := listen(path) // that of a process that was killed
	if err != nil {
		t.Fatal(err)
	}
	old.remove()
	if _, err := os.Lstat(path); err != nil {
		t.Error("the socket of the successor was taken away")
	}
	k.remove()
	if _, err := os.Lstat(path); err == nil {
		t.Error("the socket is still there")
	}
	if err := os.WriteFile(path, []byte("penting"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := listen(path); err == nil {
		t.Error("a file was replaced")
	}
	if b, _ := os.ReadFile(path); string(b) != "penting" {
		t.Error("a file was damaged")
	}
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(filepath.Join(dir, "lain"), path); err != nil {
		t.Fatal(err)
	}
	if _, err := listen(path); err == nil {
		t.Error("a link was followed or replaced")
	}
}

// logrotate.sh copies the log and empties it, while it stays open here.
func TestTheLogGoesOnAfterItWasEmptied(t *testing.T) {
	b := start(t, settings)
	b.passes(bad("j1"))
	if err := os.Truncate(options(b.dir).Log, 0); err != nil {
		t.Fatal(err)
	}
	b.passes(bad("j2"))
	if got := b.lines(); len(got) != 1 || got[0].ID != "j2" {
		t.Errorf("%+v", got)
	}
}

func TestAnEngineThatFailsLetsTheRequestPass(t *testing.T) {
	b := start(t, settings)
	if !b.passes(request("POST", "/kontak", form, "rusak=ya&isi="+marker)) {
		t.Error("without a score it must pass")
	}
	if s := b.status(); s.Error != "the engine failed on a request" {
		t.Errorf("%+v", s)
	}
	b.s.load(options(b.dir).Config)
	now := b.s.rules.Load()
	b.s.rules.Store(&rules{config: now.config, sum: now.sum}) // no engine: every look at it panics
	if !b.passes(bad("k1")) {
		t.Error("after a panic it must pass")
	}
	b.send("log", bad("k2"))
	b.lines()
	if s := b.status(); s.Error != "the engine failed on a request" || s.Checked != 0 {
		t.Errorf("%+v", s)
	}
}

func TestTheStatusHasTheAgreedShape(t *testing.T) {
	b := start(t, settings)
	a, err := b.client["status"].Get("http://macpanel/")
	if err != nil {
		t.Fatal(err)
	}
	defer a.Body.Close()
	var got map[string]any
	if err := json.NewDecoder(a.Body).Decode(&got); err != nil {
		t.Fatal(err)
	}
	keys := []string{}
	for k := range got {
		keys = append(keys, k)
	}
	slices.Sort(keys)
	if want := []string{"blocked", "checked", "config", "crs", "dropped", "engine", "error", "pass", "skipped", "started", "unknown", "v", "would"}; !reflect.DeepEqual(keys, want) {
		t.Errorf("%v", keys)
	}
	if s := b.status(); s.V != 1 || time.Now().Unix()-s.Started > 60 || !strings.HasPrefix(s.Crs, "4.25.") || len(s.Skipped) != 4 {
		t.Errorf("%+v", s)
	}
	for method, path := range map[string]string{"POST": "/", "GET": "/lain"} {
		r, _ := http.NewRequestWithContext(t.Context(), method, "http://macpanel"+path, nil)
		if a, err := b.client["status"].Do(r); err != nil || a.StatusCode != 404 || a.Body.Close() != nil {
			t.Errorf("%s %s: %v %v", method, path, a, err)
		}
	}
}

func TestManyAtOnceWhileTheSettingsChange(t *testing.T) {
	b := start(t, settings, func(s *service) { s.patience = time.Minute })
	var all sync.WaitGroup
	for i := range 40 {
		all.Go(func() {
			if b.passes(bad(fmt.Sprint("l", i))) {
				t.Error("it passed")
			}
			b.send("log", bad(fmt.Sprint("l", i)))
			b.s.load(options(b.dir).Config)
			b.status()
		})
	}
	all.Wait()
	if n, s := len(b.lines()), b.status(); s.Blocked != 40 || s.Would+s.Dropped != 40 || int64(n) != s.Blocked+s.Would {
		t.Errorf("%d lines, %+v", n, s)
	}
}
