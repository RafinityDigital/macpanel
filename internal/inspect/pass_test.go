package inspect

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

const (
	noon     = 1798800000 // the time of the tests
	neighbor = "203.0.113.8"
)

var otherKey = strings.Repeat("d3c2b1a0", 8)

// clock is the time of a service, which a test can move.
type clock struct{ atomic.Int64 }

func (c *clock) use(s *service) {
	s.now = func() time.Time { return time.Unix(c.Load(), 0) }
}

// checkBox is a running process that only has the check page of toko, at noon.
func checkBox(t *testing.T) (*box, *clock) {
	t.Helper()
	c := &clock{}
	c.Store(noon)
	return start(t, checking(testKey, "1798800000"), c.use), c
}

// reply is what comes back from pass.sock.
type reply struct {
	code    int
	body    string
	header  http.Header
	cookies []string
}

// check sends something to pass.sock as nginx does, from 203.0.113.7 to toko unless the headers say something else.
func (b *box) check(method, body string, headers ...string) reply {
	b.t.Helper()
	ctx, stop := context.WithTimeout(b.t.Context(), 30*time.Second)
	defer stop()
	r, err := http.NewRequestWithContext(ctx, method, "http://toko.contoh.com/.macpanel/check", strings.NewReader(body))
	if err != nil {
		b.t.Fatal(err)
	}
	r.Header.Set("X-Mp-Site", "toko")
	r.Header.Set("X-Mp-Ip", "203.0.113.7")
	for i := 0; i < len(headers); i += 2 {
		r.Header.Set(headers[i], headers[i+1])
	}
	a, err := b.client["pass"].Do(r)
	if err != nil {
		b.t.Error(err)
		return reply{}
	}
	defer a.Body.Close()
	text, _ := io.ReadAll(a.Body)
	return reply{a.StatusCode, string(text), a.Header, a.Header.Values("Set-Cookie")}
}

// question asks for one and returns its text.
func (b *box) question(headers ...string) string {
	b.t.Helper()
	a := b.check("GET", "", headers...)
	var q struct {
		C string
		B int
	}
	if err := json.Unmarshal([]byte(a.body), &q); err != nil || a.code != 200 || q.B != 13 || len(a.cookies) != 0 {
		b.t.Fatalf("no question: %+v", a)
	}
	return q.C
}

// zeros counts the bits at the start of the SHA-256 of an answer.
func zeros(c string, n int) (bits int) {
	sum := sha256.Sum256(fmt.Appendf(nil, "%s:%d", c, n))
	for head := binary.BigEndian.Uint64(sum[:]); head>>63 == 0 && bits < 64; head <<= 1 {
		bits++
	}
	return bits
}

// solve finds the first number that fits, as the script of the check page does.
func solve(c string, fits func(bits int) bool) int {
	n := 0
	for !fits(zeros(c, n)) {
		n++
	}
	return n
}

func enough(bits int) bool { return bits >= 13 }

func answerTo(c string, n int) string { return fmt.Sprintf(`{"c":"%s","n":%d}`, c, n) }

// passed answers a question the right way and returns the value of mp_pass.
func (b *box) passed(headers ...string) string {
	b.t.Helper()
	c := b.question(headers...)
	a := b.check("POST", answerTo(c, solve(c, enough)), headers...)
	if a.code != 200 || len(a.cookies) != 2 {
		b.t.Fatalf("no pass: %+v", a)
	}
	v, _, _ := strings.Cut(strings.TrimPrefix(a.cookies[0], "mp_pass="), ";")
	return v
}

// The values come from a small program in another language that follows the agreement, not from the code that is tested.
func TestAQuestionAndAPassHaveTheAgreedShape(t *testing.T) {
	b, _ := checkBox(t)
	const c = "1798800000.1b63b1d55744445c76799a75f08b064b"
	a := b.check("GET", "")
	if a.code != 200 || strings.TrimSpace(a.body) != `{"c":"`+c+`","b":13}` || a.header.Get("Content-Type") != "application/json" || a.header.Get("Cache-Control") != "no-store" {
		t.Errorf("%+v", a)
	}
	a = b.check("POST", answerTo(c, 4981))
	want := []string{"mp_pass=DTik8-y3ilt_ozDxCa6yQA,1798821600; Path=/; SameSite=Lax; Max-Age=21600; HttpOnly", "mp_seen=1; Path=/; SameSite=Lax; Max-Age=21600"}
	if a.code != 200 || strings.TrimSpace(a.body) != "{}" || !slices.Equal(a.cookies, want) || a.header.Get("Cache-Control") != "no-store" {
		t.Errorf("%+v", a)
	}
	a = b.check("POST", answerTo(c, 4981), "X-Mp-Https", "1")
	for i := range want {
		want[i] += "; Secure"
	}
	if !slices.Equal(a.cookies, want) {
		t.Errorf("%q", a.cookies)
	}
}

// nginx compares with the text that it sent, so an address is signed as it was written, not as Go would write it.
func TestTheAddressIsSignedAsNginxWritesIt(t *testing.T) {
	b, _ := checkBox(t)
	for ip, want := range map[string]string{"2001:db8::7": "zk0j383TNSlsvEdHnmD8gw,1798821600", "::ffff:203.0.113.7": "0blyeXq5ZoqVy5CoYqzm6A,1798821600"} {
		if got := b.passed("X-Mp-Ip", ip); got != want {
			t.Errorf("%s: %s", ip, got)
		}
	}
}

func TestAnAnswerIsOnlyGoodForWhoWasAsked(t *testing.T) {
	two := strings.Replace(checking(testKey, "1798800000"), `"pass":{`, `"pass":{"kedai":{"key":"`+testKey+`","since":1},`, 1) // the same key, so that only the name differs
	b := start(t, two)
	c := b.question()
	n := solve(c, enough)
	right := answerTo(c, n)
	for _, body := range []string{right, right, fmt.Sprintf(`{"c":"%s","n":"%d"}`, c, n)} { // two tabs, and a script that sends the number as a text
		if a := b.check("POST", body); a.code != 200 {
			t.Errorf("%s: %+v", body, a)
		}
	}
	for name, h := range map[string][]string{"address": {"X-Mp-Ip", neighbor}, "site": {"X-Mp-Site", "kedai"}} {
		if a := b.check("POST", right, h...); a.code != 403 || len(a.cookies) != 0 {
			t.Errorf("another %s: %+v", name, a)
		}
	}
	own, hers := b.passed(), b.passed("X-Mp-Ip", neighbor)
	if value, _, _ := strings.Cut(own, ","); strings.HasPrefix(hers, value) {
		t.Error("two addresses have the same pass")
	}
}

func TestWhatIsNoRightAnswerIsRefused(t *testing.T) {
	b, _ := checkBox(t)
	c := b.question()
	n := solve(c, enough)
	at, mac, _ := strings.Cut(c, ".")
	// made looks for the right number too, so that nothing but the question is wrong.
	made := func(c string) string { return answerTo(c, solve(c, enough)) }
	full := strings.Replace(answerTo(c, n), "{", "{"+strings.Repeat(" ", 512-len(answerTo(c, n))), 1)
	if a := b.check("POST", full); len(full) != 512 || a.code != 200 {
		t.Errorf("%d bytes: %+v", len(full), a)
	}
	for name, body := range map[string]string{
		"a bit too little":       answerTo(c, solve(c, func(bits int) bool { return bits == 12 })),
		"a wrong number":         answerTo(c, solve(c, func(bits int) bool { return bits == 0 })),
		"its own time":           made(strconv.Itoa(noon-1) + "." + mac),
		"its own signature":      made(at + "." + strings.Repeat("0", 32)),
		"no signature":           made(at + "."),
		"no dot":                 made(at),
		"half a signature":       made(c[:len(c)-1]),
		"a longer signature":     made(c + "0"),
		"large letters":          made(strings.ToUpper(c)),
		"another way to write 1": made("+" + c),
		"a zero in front":        made("0" + c),
		"empty":                  "",
		"no JSON":                strings.Repeat("x", 300),
		"half of it":             strings.TrimSuffix(answerTo(c, n), "}"),
		"two of them":            answerTo(c, n) + answerTo(c, n),
		"null":                   "null",
		"a list":                 "[" + answerTo(c, n) + "]",
		"no number":              `{"c":"` + c + `"}`,
		"a text for a number":    `{"c":"` + c + `","n":"abc"}`,
		"a number for a text":    `{"c":1798800000,"n":` + strconv.Itoa(n) + `}`,
		"a byte too many":        full + " ",
		"far too large":          full + strings.Repeat(" ", 1<<20),
	} {
		if a := b.check("POST", body); a.code != 403 || len(a.cookies) != 0 || strings.Contains(a.body, c) {
			t.Errorf("%s: %+v", name, a)
		}
	}
	if s := b.status(); s.Pass["toko"] != (counted{1, 1}) || s.Error != "" {
		t.Errorf("%+v", s)
	}
}

func TestAQuestionGetsOld(t *testing.T) {
	b, now := checkBox(t)
	c := b.question()
	right := answerTo(c, solve(c, enough))
	for age, want := range map[int64]int{-1: 403, 0: 200, 60: 200, 120: 200, 121: 403, 86400: 403} {
		now.Store(noon + age)
		if a := b.check("POST", right); a.code != want {
			t.Errorf("after %d seconds: %+v", age, a)
		}
	}
}

func TestOnlySitesWithACheckPageAreAnswered(t *testing.T) {
	b := start(t, strings.Replace(settings, `"sites"`, `"pass":{"kedai":{"key":"`+testKey+`","since":1}},"sites"`, 1))
	for _, method := range []string{"GET", "POST"} {
		for _, name := range []string{"toko", "", "kedai|", "KEDAI"} { // the forms of toko are looked at, but it has no check page
			if a := b.check(method, "", "X-Mp-Site", name); a.code != 404 || len(a.cookies) != 0 {
				t.Errorf("%s %q: %+v", method, name, a)
			}
		}
	}
	for _, ip := range []string{"", "toko", "203.0.113.7|toko", "fe80::1%x|toko", "203.0.113.7, 203.0.113.8"} {
		if a := b.check("GET", "", "X-Mp-Site", "kedai", "X-Mp-Ip", ip); a.code != 403 {
			t.Errorf("address %q: %+v", ip, a)
		}
	}
	for _, method := range []string{"PUT", "DELETE", "HEAD", "APAPUN"} {
		if a := b.check(method, "", "X-Mp-Site", "kedai"); a.code != 405 || len(a.cookies) != 0 {
			t.Errorf("%s: %+v", method, a)
		}
	}
	if s := b.status(); len(s.Pass) != 1 || s.Pass["kedai"] != (counted{}) {
		t.Errorf("%+v", s)
	}
}

// again gives the process new settings as macpanel does, and waits until it goes by them.
func (b *box) again(config string) {
	b.t.Helper()
	b.configure(config)
	b.reload <- os.Interrupt
	sum := sha256.Sum256([]byte(config))
	b.until("the settings", func() bool { return b.status().Config == hex.EncodeToString(sum[:]) })
}

func TestANewKeyEndsWhatTheOldOneSigned(t *testing.T) {
	b, _ := checkBox(t)
	c := b.question()
	right, before := answerTo(c, solve(c, enough)), b.passed()
	b.again(checking(otherKey, "1798800001"))
	if a := b.check("POST", right); a.code != 403 {
		t.Errorf("an answer to a question of before: %+v", a)
	}
	// Both were given in the same second, so only the key makes the difference.
	if after := b.passed(); after == before {
		t.Error("the pass of before is still good")
	}
	b.again(`{"v":1,"limit":131072,"sites":{}}`)
	if a := b.check("GET", ""); a.code != 404 {
		t.Errorf("it is switched off: %+v", a)
	}
}

func TestWrongSettingsLeaveTheKeysAsTheyAre(t *testing.T) {
	b, _ := checkBox(t)
	c := b.question()
	b.configure(checking(otherKey+"0", "1798800001"))
	b.reload <- os.Interrupt
	b.until("the error", func() bool { return b.status().Error == "pass.toko.key" })
	if a := b.check("POST", answerTo(c, solve(c, enough))); a.code != 200 {
		t.Errorf("%+v", a)
	}
}

func TestQuestionsAndPassesAreCountedSinceItWasSwitchedOn(t *testing.T) {
	b, _ := checkBox(t)
	count := func(want counted) {
		t.Helper()
		if s := b.status(); len(s.Pass) != 1 || s.Pass["toko"] != want {
			t.Errorf("%+v, not %+v", s.Pass, want)
		}
	}
	count(counted{})
	b.question()
	b.passed()
	b.check("POST", "{}")
	count(counted{2, 1})
	b.again(strings.Replace(checking(testKey, "1798800000"), `"sites":{}`, `"sites":{"lain":{"profile":"common","allow":[]}}`, 1)) // something else changed
	count(counted{2, 1})
	b.passed()
	count(counted{3, 2})
	b.again(checking(otherKey, "1798800001"))
	count(counted{})
}

// With the settings of 1.16 nothing changes, except that there is a socket where nobody is known.
func TestSettingsWithoutACheckPageStayAsTheyWere(t *testing.T) {
	b := start(t, settings)
	sum := sha256.Sum256([]byte(settings))
	if s := b.status(); s.Config != hex.EncodeToString(sum[:]) || s.Error != "" || s.Pass == nil || len(s.Pass) != 0 {
		t.Errorf("%+v", s)
	}
	if a := b.check("GET", ""); a.code != 404 {
		t.Errorf("%+v", a)
	}
	if b.passes(bad("q1")) {
		t.Error("the forms are not looked at any more")
	}
}

// The key is as good as a pass for everybody, and what strangers send is never written down.
func TestNeitherTheKeyNorWhatWasSentIsShown(t *testing.T) {
	b, _ := checkBox(t)
	const sent = "KucingHitam77"
	seen := ""
	for _, a := range []reply{b.check("GET", ""), b.check("POST", `{"c":"`+sent+`","n":1}`), b.check("POST", sent), b.check("GET", "", "X-Mp-Site", sent), b.check("PUT", sent), b.check("GET", "", "X-Mp-Ip", sent)} {
		seen += fmt.Sprintf("%+v\n", a)
	}
	b.passed()
	b.configure(checking(testKey+"0", "1"))
	b.reload <- os.Interrupt
	b.until("the error", func() bool { return b.status().Error != "" })
	a, err := b.client["status"].Get("http://macpanel/")
	if err != nil {
		t.Fatal(err)
	}
	defer a.Body.Close()
	text, _ := io.ReadAll(a.Body)
	log, err := os.ReadFile(options(b.dir).Log)
	if err != nil || len(log) != 0 {
		t.Errorf("%v, in the log: %s", err, log)
	}
	if seen += string(text); strings.Contains(seen, testKey) || strings.Contains(seen, sent) {
		t.Errorf("%s", seen)
	}
}

// Every place of the forms is taken and every copy waits, as in a flood of forms. The check page goes by it.
func TestTheCheckPageDoesNotWaitForTheForms(t *testing.T) {
	both := strings.Replace(settings, `"sites"`, `"pass":{"toko":{"key":"`+testKey+`","since":1}},"sites"`, 1)
	b := start(t, both, func(s *service) { s.patience = time.Hour })
	for range cap(b.s.places) {
		b.s.places <- struct{}{}
	}
	var held sync.WaitGroup
	for i := range 20 {
		held.Go(func() { b.passes(bad(fmt.Sprint("r", i))) })
	}
	for i := range waiting + 1 {
		b.send("log", bad(fmt.Sprint("s", i)))
	}
	b.until("a full queue", func() bool { return b.status().Dropped == 1 })
	b.passed()
	if s := b.status(); s.Checked != 0 || s.Pass["toko"] != (counted{1, 1}) {
		t.Errorf("%+v", s)
	}
	for range cap(b.s.places) {
		<-b.s.places
	}
	held.Wait()
}

func TestManyPassesWhileTheSettingsChange(t *testing.T) {
	b, _ := checkBox(t)
	c := b.question()
	right := answerTo(c, solve(c, enough))
	var all sync.WaitGroup
	for range 20 {
		all.Go(func() {
			for range 5 {
				if q, a := b.check("GET", ""), b.check("POST", right); q.code != 200 || a.code != 200 {
					t.Errorf("%+v %+v", q, a)
				}
				b.s.load(options(b.dir).Config)
			}
		})
	}
	all.Wait()
	if s := b.status(); s.Pass["toko"] != (counted{101, 100}) {
		t.Errorf("%+v", s.Pass)
	}
}

// nginxConf has what matters of the public block of a site: who asks for a question, and how nginx looks at the pass. It listens at a socket, so it takes no port.
const nginxConf = `worker_processes 1; daemon off; master_process off; pid DIR/n.pid; error_log DIR/err.log;
events { worker_connections 64; }
http {
  access_log off; client_body_temp_path DIR/t1; proxy_temp_path DIR/t2; fastcgi_temp_path DIR/t3; uwsgi_temp_path DIR/t4; scgi_temp_path DIR/t5;
  map $http_x_test_ip $mp_client { default $remote_addr; ~. $http_x_test_ip; }
  map $host $mp_pass_key { default KEY1; baru.public.invalid KEY2; }
  server {
    listen unix:DIR/n.sock;
    server_name toko.public.invalid baru.public.invalid;
    secure_link $cookie_mp_pass;
    secure_link_md5 "$secure_link_expires|$mp_client|toko|$mp_pass_key";
    location = /.macpanel/check {
      proxy_pass http://unix:DIR/pass.sock:;
      proxy_set_header X-Mp-Site toko; proxy_set_header X-Mp-Ip $mp_client; proxy_set_header X-Mp-Https ""; proxy_set_header Cookie "";
    }
    location / { if ($secure_link != 1) { return 503; } return 200 toko; }
  }
}
`

// The pass has to fit what nginx works out by itself, to the last character.
func TestNginxTakesThePass(t *testing.T) {
	bin, err := exec.LookPath("nginx")
	if err != nil {
		t.Skip("no nginx")
	}
	if v, err := exec.Command(bin, "-V").CombinedOutput(); err != nil || !bytes.Contains(v, []byte("http_secure_link_module")) {
		t.Skip("an nginx without secure_link")
	}
	var back atomic.Int64 // seconds that the program is behind
	b := start(t, checking(testKey, "1"), func(s *service) {
		s.now = func() time.Time { return time.Now().Add(-time.Duration(back.Load()) * time.Second) }
	})
	conf := filepath.Join(b.dir, "nginx.conf")
	if err := os.WriteFile(conf, []byte(strings.NewReplacer("DIR", b.dir, "KEY1", testKey, "KEY2", otherKey).Replace(nginxConf)), 0o600); err != nil {
		t.Fatal(err)
	}
	var said bytes.Buffer
	c := exec.Command(bin, "-e", filepath.Join(b.dir, "err.log"), "-p", b.dir+"/", "-c", conf)
	c.Stdout, c.Stderr = &said, &said
	if err := c.Start(); err != nil {
		t.Fatal(err)
	}
	ended := make(chan struct{})
	go func() { _ = c.Wait(); close(ended) }()
	t.Cleanup(func() { _ = c.Process.Kill(); <-ended })
	path := filepath.Join(b.dir, "n.sock")
	b.until("nginx", func() bool {
		select {
		case <-ended:
			t.Fatalf("nginx does not run: %s", said.String())
		default:
		}
		c, err := net.Dial("unix", path)
		return err == nil && c.Close() == nil
	})
	web := &http.Client{Transport: &http.Transport{DisableKeepAlives: true, DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
		var d net.Dialer
		return d.DialContext(ctx, "unix", path)
	}}}
	ask := func(method, host, page, ip, body, pass string) (int, string, []*http.Cookie) {
		t.Helper()
		r, err := http.NewRequestWithContext(t.Context(), method, "http://"+host+".public.invalid"+page, strings.NewReader(body))
		if err != nil {
			t.Fatal(err)
		}
		r.Header.Set("X-Test-Ip", ip)
		r.Header.Set("X-Mp-Ip", neighbor) // nginx writes over these
		r.Header.Set("X-Mp-Https", "1")
		r.Header.Set("Cookie", "lain=1; mp_pass="+pass)
		a, err := web.Do(r)
		if err != nil {
			t.Fatal(err)
		}
		defer a.Body.Close()
		text, _ := io.ReadAll(a.Body)
		return a.StatusCode, string(text), a.Cookies()
	}
	get := func(ip string) string {
		t.Helper()
		_, text, _ := ask("GET", "toko", "/.macpanel/check", ip, "", "")
		var q struct{ C string }
		if err := json.Unmarshal([]byte(text), &q); err != nil {
			t.Fatalf("%v: %s", err, text)
		}
		code, text, got := ask("POST", "toko", "/.macpanel/check", ip, answerTo(q.C, solve(q.C, enough)), "")
		if code != 200 || len(got) != 2 || got[0].Name != "mp_pass" || got[0].Secure || got[1].Name != "mp_seen" {
			t.Fatalf("%d %s %v", code, text, got)
		}
		return got[0].Value
	}
	opens := func(host, ip, pass string) bool {
		t.Helper()
		code, text, _ := ask("GET", host, "/", ip, "", pass)
		if (code != 200 || text != "toko") && code != 503 {
			t.Errorf("%d %s", code, text)
		}
		return code == 200
	}

	const ip = "203.0.113.7"
	pass := get(ip)
	value, until, _ := strings.Cut(pass, ",")
	end, err := strconv.ParseInt(until, 10, 64)
	if err != nil {
		t.Fatal(pass)
	}
	if !opens("toko", ip, pass) {
		t.Errorf("nginx does not take %s", pass)
	}
	for _, other := range []string{"2001:db8::7", "::ffff:203.0.113.7"} {
		if !opens("toko", other, get(other)) {
			t.Errorf("nginx does not take the pass of %s", other)
		}
	}
	if opens("toko", ip, "") || opens("toko", neighbor, pass) || opens("toko", ip, fmt.Sprintf("%s,%d", value, end+9999)) || opens("toko", ip, value) {
		t.Error("opened without a pass of its own")
	}
	back.Store(21600 + 60)
	if old := get(ip); opens("toko", ip, old) {
		t.Error("a pass is good for longer than six hours")
	}
	back.Store(0)
	b.again(checking(otherKey, "2")) // nginx gets the new key at the same time, here as another name
	if opens("baru", ip, pass) || !opens("baru", ip, get(ip)) {
		t.Error("the new key does not count")
	}
}

// pipes is a listener with a visitor for everyone who asks, and counts who is inside.
type pipes struct {
	net.Listener
	inside, most atomic.Int64
}

type piped struct {
	net.Conn
	gone func()
}

func (l *pipes) Accept() (net.Conn, error) {
	c, _ := net.Pipe()
	l.most.Store(max(l.most.Load(), l.inside.Add(1)))
	return piped{c, sync.OnceFunc(func() { l.inside.Add(-1) })}, nil
}

func (c piped) Close() error {
	c.gone()
	return c.Conn.Close()
}

func TestOnlySoManyComeInAtOnce(t *testing.T) {
	from := &pipes{}
	l := crowd{from, make(chan struct{}, 3)}
	in := make(chan net.Conn, 50)
	go func() {
		for range cap(in) {
			c, _ := l.Accept()
			in <- c
		}
	}()
	held := []net.Conn{}
	for range cap(in) {
		held = append(held, <-in)
		if len(held) == 3 {
			_ = held[0].Close()
			_ = held[0].Close() // net/http closes some twice, and that must not make room for two
			held = held[1:]
		}
	}
	if most := from.most.Load(); most != 3 {
		t.Errorf("%d at once", most)
	}
}

func TestTheCrowdAtTheCheckPageIsLimited(t *testing.T) {
	b, _ := checkBox(t)
	if cap(b.s.guests) != 256 {
		t.Errorf("%d at once", cap(b.s.guests))
	}
	var held []net.Conn
	for range 5 {
		c, err := net.Dial("unix", filepath.Join(b.dir, "pass.sock"))
		if err != nil {
			t.Fatal(err)
		}
		held = append(held, c)
	}
	b.until("all of them", func() bool { return len(b.s.guests) == 6 }) // and a place for who comes next
	for _, c := range held {
		_ = c.Close()
	}
	b.until("their places", func() bool { return len(b.s.guests) == 1 })
}

// nginx keeps connections open for later, and each of them would hold a place.
func TestAConnectionEndsWithItsAnswer(t *testing.T) {
	b, _ := checkBox(t)
	c, err := net.Dial("unix", filepath.Join(b.dir, "pass.sock"))
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	_ = c.SetDeadline(time.Now().Add(20 * time.Second)) // an idle one is kept for 30
	fmt.Fprint(c, "GET /.macpanel/check HTTP/1.1\r\nHost: toko\r\nX-Mp-Site: toko\r\nX-Mp-Ip: 203.0.113.7\r\n\r\n")
	if text, err := io.ReadAll(c); err != nil || !bytes.Contains(text, []byte(`"b":13`)) {
		t.Errorf("%v %s", err, text)
	}
}
