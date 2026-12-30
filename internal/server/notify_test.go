package server_test

import (
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/hardware"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/tasks"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const topic = "TopikRahasiaPanjang12345"

type ntfyMsg struct {
	Path, Title, Priority, Tags, Body string
}

type fakeNtfy struct {
	mu   sync.Mutex
	msgs []ntfyMsg
	code int
	srv  *httptest.Server
}

func newFakeNtfy(t *testing.T) *fakeNtfy {
	f := &fakeNtfy{code: 200}
	f.srv = httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		b, _ := io.ReadAll(r.Body)
		f.mu.Lock()
		f.msgs = append(f.msgs, ntfyMsg{r.URL.Path, r.Header.Get("Title"), r.Header.Get("Priority"), r.Header.Get("Tags"), string(b)})
		code := f.code
		f.mu.Unlock()
		w.WriteHeader(code)
	}))
	t.Cleanup(f.srv.Close)
	return f
}

func (f *fakeNtfy) n() int { f.mu.Lock(); defer f.mu.Unlock(); return len(f.msgs) }
func (f *fakeNtfy) last() ntfyMsg {
	f.mu.Lock()
	defer f.mu.Unlock()
	if len(f.msgs) == 0 {
		return ntfyMsg{}
	}
	return f.msgs[len(f.msgs)-1]
}
func (f *fakeNtfy) setCode(c int) { f.mu.Lock(); f.code = c; f.mu.Unlock() }

type nenv struct {
	*testing.T
	f *fakeNtfy
}

// setupNotify builds the environment: a fake ntfy, notifications on (min=bad) and a CPU temperature that can be set.
func setupNotify(t *testing.T, min string) (*nenv, func(cpu float64) time.Time, func(string, string) (int, string), func() map[string]any, interface{}) {
	t.Helper()
	o := testenv.NewOpsEnv(t, "")
	f := newFakeNtfy(t)
	overview.SetNotifyHTTP(o.App, f.srv.Client(), true)
	temp := 50.0
	hardware.SetFetch(o.App, func() (hardware.Snapshot, error) { return goodSnap(temp), nil }, nil)
	o.Stepup()
	body := `{"server":"` + f.srv.URL + `","topic":"` + topic + `","min":"` + min + `","enabled":true}`
	if code, b := o.Post("/api/notify", body); code != 200 {
		t.Fatalf("configuration: %d %s", code, b)
	}
	tick := func(cpu float64) time.Time {
		temp = cpu
		o.Advance(61 * time.Second)
		hardware.Sample(o.App, o.Now())
		overview.NotifyTick(o.App, o.Now())
		return o.Now()
	}
	get := func() map[string]any {
		var m map[string]any
		_ = json.Unmarshal(o.Do("GET", "/api/notify", "", o.Cookie, "", nil).Body.Bytes(), &m)
		return m
	}
	return &nenv{T: t, f: f}, tick, o.Post, get, o
}

func TestNotifyFirstRunBaselineIsSilentThenSendsNewAlert(t *testing.T) {
	n, tick, _, _, _ := setupNotify(t, "bad")
	tick(97) // the alert already exists when notifications first run: recorded, not sent
	if n.f.n() != 0 {
		t.Fatalf("turning on for the first time must not flood with old messages: %d messages", n.f.n())
	}
	tick(50) // recovered without ever being sent: no orphan "recovered" message
	if n.f.n() != 0 {
		t.Fatalf("the recovery of an alert that was never sent must not send anything: %d", n.f.n())
	}
	tick(97) // new alert, first tick: debounce
	if n.f.n() != 0 {
		t.Fatal("a new alert should wait out the 2 tick debounce")
	}
	tick(97)
	if n.f.n() != 1 {
		t.Fatalf("one message should be sent after 2 ticks, got %d", n.f.n())
	}
	m := n.f.last()
	if m.Path != "/"+topic || m.Priority != "high" || !strings.Contains(m.Title, "Suhu CPU tinggi") || m.Body != "97 °C" || m.Tags != "rotating_light" {
		t.Fatalf("%+v", m)
	}
	tick(97)
	tick(97)
	if n.f.n() != 1 {
		t.Fatalf("the same alert must not be sent again: %d", n.f.n())
	}
	tick(50)
	if n.f.n() != 2 || !strings.HasPrefix(n.f.last().Title, "MacPanel pulih:") || n.f.last().Tags != "white_check_mark" {
		t.Fatalf("there should be a recovery message: %d %+v", n.f.n(), n.f.last())
	}
	tick(50)
	tick(50)
	if n.f.n() != 2 {
		t.Fatal("there must be no more messages after the recovery")
	}
}

func TestNotifyFlappingBelowDebounceSendsNothing(t *testing.T) {
	n, tick, _, _, _ := setupNotify(t, "bad")
	tick(50)
	for i := 0; i < 6; i++ { // up and down on every tick: never 2 in a row
		tick(97)
		tick(50)
	}
	if n.f.n() != 0 {
		t.Fatalf("an alert that flickers every minute must not send anything: %d", n.f.n())
	}
}

func TestNotifyMinimumLevel(t *testing.T) {
	n, tick, _, _, _ := setupNotify(t, "bad")
	tick(50)
	tick(88) // warn (85..95)
	tick(88)
	tick(88)
	if n.f.n() != 0 {
		t.Fatalf("min=bad must not send a 'warn' alert: %d", n.f.n())
	}
	n2, tick2, _, _, _ := setupNotify(t, "warn")
	tick2(50)
	tick2(88)
	tick2(88)
	if n2.f.n() != 1 || n2.f.last().Priority != "default" || n2.f.last().Tags != "warning" {
		t.Fatalf("min=warn should send 'warn' with normal priority: %d %+v", n2.f.n(), n2.f.last())
	}
}

func TestNotifyEscalationAndReminder(t *testing.T) {
	n, tick, _, _, _ := setupNotify(t, "warn")
	tick(50)
	tick(88)
	tick(88) // warn is sent
	if n.f.n() != 1 {
		t.Fatalf("first warn: %d", n.f.n())
	}
	tick(97) // rises to bad: send again
	if n.f.n() != 2 || n.f.last().Priority != "high" {
		t.Fatalf("an escalation should send again with high priority: %d %+v", n.f.n(), n.f.last())
	}
	for i := 0; i < 5; i++ { // 5 more minutes: not time for a reminder yet
		tick(97)
	}
	if n.f.n() != 2 {
		t.Fatalf("less than 6 hours, there must be no reminder: %d", n.f.n())
	}
}

// A task that calls `lab` stays like that until somebody edits it: one message, and no reminder every few hours of the day.
func TestATaskThatCallsLabIsSentOnce(t *testing.T) {
	n, _, _, _, e := setupNotify(t, "bad")
	a, now := testenv.AppOf(e), testenv.AppOf(e).Now()
	a.Now = func() time.Time { return now }
	old := false
	tasks.SetFetch(a, func() ([]tasks.Health, bool) {
		return []tasks.Health{{Kind: "job", Name: "cadang", State: "terjadwal", Exit: "0", Runs: 1, Old: old}}, true
	})
	tick := func(times int) {
		for range times {
			now = now.Add(61 * time.Second)
			tasks.Sample(a)
			overview.NotifyTick(a, now)
		}
	}
	tick(1)
	old = true // the update to 1.13.0
	tick(3)
	if n.f.n() != 1 || !strings.Contains(n.f.last().Title, "cadang memanggil perintah yang sudah berhenti") || !strings.Contains(n.f.last().Body, "ganti lab dengan macpanel") {
		t.Fatalf("%d %+v", n.f.n(), n.f.last())
	}
	for range 4 {
		now = now.Add(7 * time.Hour)
		tick(2)
	}
	if n.f.n() != 1 {
		t.Fatalf("it was sent again: %d %+v", n.f.n(), n.f.last())
	}
	old = false
	tick(3)
	if n.f.n() != 2 || !strings.HasPrefix(n.f.last().Title, "MacPanel pulih:") {
		t.Fatalf("%d %+v", n.f.n(), n.f.last())
	}
}

// A message about rising to "bad" that failed to go out used to be lost: the level was already recorded, so the next reminder came only 6 hours later.
func TestNotifyFailedEscalationIsRetried(t *testing.T) {
	n, tick, _, _, _ := setupNotify(t, "warn")
	tick(50)
	tick(88)
	tick(88)
	n.f.setCode(500)
	tick(97)
	n.f.setCode(200)
	before := n.f.n()
	tick(97)
	if n.f.n() != before+1 || n.f.last().Priority != "high" {
		t.Fatalf("a failed escalation should be tried again: %d -> %d %+v", before, n.f.n(), n.f.last())
	}
	tick(97)
	if n.f.n() != before+1 {
		t.Fatal("must not be repeated once it was sent")
	}
}

func TestNotifyDeliveryFailureIsRetriedAndNeverLeaksTopic(t *testing.T) {
	n, tick, _, get, _ := setupNotify(t, "bad")
	tick(50)
	n.f.setCode(500)
	tick(97)
	tick(97) // sending fails
	last, _ := get()["last"].(map[string]any)
	if last["ok"] != false || !strings.Contains(last["error"].(string), "HTTP 500") {
		t.Fatalf("the failure should be recorded: %v", last)
	}
	n.f.setCode(200)
	before := n.f.n()
	tick(97) // tried again
	if n.f.n() != before+1 {
		t.Fatalf("a failed delivery should be tried again on the next tick (%d -> %d)", before, n.f.n())
	}
	if l, _ := get()["last"].(map[string]any); l["ok"] != true {
		t.Fatalf("after a success the last status should be ok: %v", l)
	}
}

func TestNotifyErrorMessageNeverContainsTopic(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	f := newFakeNtfy(t)
	overview.SetNotifyHTTP(o.App, f.srv.Client(), true)
	o.Stepup()
	o.Post("/api/notify", `{"server":"`+f.srv.URL+`","topic":"`+topic+`"}`)
	f.srv.Close() // server down: unless cleaned, the network error contains the full URL including the topic
	code, body := o.Post("/api/notify/test", `{}`)
	if code != 200 || strings.Contains(body, topic) {
		t.Fatalf("the error must not contain the topic: %d %s", code, body)
	}
	var r struct {
		OK    bool
		Error string
	}
	_ = json.Unmarshal([]byte(body), &r)
	if r.OK || r.Error == "" {
		t.Fatalf("should fail with a message: %s", body)
	}
}

func TestNotifyRateLimitHoldsInsteadOfDropping(t *testing.T) {
	n, tick, _, _, o := setupNotify(t, "bad")
	_ = o
	tick(50)
	for i := 0; i < 15; i++ { // 45 ticks = 45 minutes (less than an hour); without the limit 30 messages would be sent
		tick(97)
		tick(97)
		tick(50)
	}
	if got := n.f.n(); got > 12 {
		t.Fatalf("the limit of 12 messages per hour was exceeded: %d", got)
	}
	if n.f.n() == 0 {
		t.Fatal("something should have been sent")
	}
}

func TestNotifyDisabledOrClearedSendsNothing(t *testing.T) {
	n, tick, post, get, _ := setupNotify(t, "bad")
	tick(50)
	if code, _ := post("/api/notify", `{"enabled":false}`); code != 200 {
		t.Fatal("turning off failed")
	}
	tick(97)
	tick(97)
	tick(97)
	if n.f.n() != 0 {
		t.Fatalf("must not send while turned off: %d", n.f.n())
	}
	if code, _ := post("/api/notify", `{"enabled":true}`); code != 200 {
		t.Fatal("turning on again failed")
	}
	if code, _ := post("/api/notify", `{"clear_topic":true}`); code != 200 {
		t.Fatal("removing the topic failed")
	}
	g := get()
	if g["topic_set"] != false || g["enabled"] != false {
		t.Fatalf("removing the topic should turn notifications off: %v", g)
	}
}

func TestNotifyConfigSecurity(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	f := newFakeNtfy(t)
	overview.SetNotifyHTTP(o.App, f.srv.Client(), true)
	body := `{"server":"` + f.srv.URL + `","topic":"` + topic + `","enabled":true}`

	if code, _ := o.Post("/api/notify", body); code != 403 {
		t.Fatalf("should give 403 without step-up, got %d", code)
	}
	o.Stepup() // creating a token needs step-up too; the created token still must not touch /api/notify
	tok, _ := o.MkToken("full")
	if code, _ := o.Bearer("GET", "/api/notify", "", tok); code != 403 {
		t.Fatalf("an API token (even 'full') should be rejected, got %d", code)
	}
	if code, _ := o.Bearer("POST", "/api/notify/test", "{}", tok); code != 403 {
		t.Fatalf("a token must not send a test: %d", code)
	}
	if w := o.Do("GET", "/api/notify", "", "", "", nil); w.Code != 401 {
		t.Fatalf("without login: %d", w.Code)
	}
	o.Stepup()
	if code, b := o.Post("/api/notify", body); code != 200 || strings.Contains(b, topic) {
		t.Fatalf("save: %d (the response must not contain the topic) %s", code, b)
	}
	if b := o.Do("GET", "/api/notify", "", o.Cookie, "", nil).Body.String(); strings.Contains(b, topic) || !strings.Contains(b, `"topic_set":true`) {
		t.Fatalf("GET must not leak the topic: %s", b)
	}
	var stored string
	_ = o.App.Store.DB.QueryRow("SELECT v FROM settings WHERE k='notify_topic_enc'").Scan(&stored)
	raw, err := hex.DecodeString(stored)
	if stored == "" || err != nil || strings.Contains(stored, topic) || strings.Contains(string(raw), topic) || strings.Contains(stored, hex.EncodeToString([]byte(topic))) {
		t.Fatalf("the topic should be stored encrypted, not as plain text or hex of plain text: %q", stored)
	}
	if len(raw) < len(topic)+12 {
		t.Fatalf("the stored value is too short for authenticated ciphertext (nonce+tag): %d bytes", len(raw))
	}
	for _, a := range o.App.Store.RecentAudit(50) {
		if strings.Contains(a.Detail, topic) || strings.Contains(a.Action, topic) {
			t.Fatalf("the topic leaked into the audit: %+v", a)
		}
	}
	found := false
	for _, a := range o.App.Store.RecentAudit(50) {
		if a.Action == "notify_config" {
			found = true
		}
	}
	if !found {
		t.Fatal("the configuration change should be recorded in the audit")
	}
	o.App.Store.DB.Exec("UPDATE users SET role='viewer'")
	if code, _ := o.Post("/api/notify", `{"enabled":false}`); code != 403 {
		t.Fatalf("a viewer must not change it: %d", code)
	}
	if w := o.Do("GET", "/api/notify", "", o.Cookie, "", nil); w.Code != 403 {
		t.Fatalf("a viewer must not read the configuration: %d", w.Code)
	}
}

func TestNotifyInputValidation(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	overview.SetNotifyHTTP(o.App, nil, false) // production validation: nothing loosened
	o.Stepup()
	bad := []string{
		`{"server":"http://ntfy.sh"}`, `{"server":"https://user:pw@ntfy.sh"}`, `{"server":"https://127.0.0.1"}`,
		`{"server":"https://169.254.169.254"}`, `{"server":"https://localhost"}`, `{"server":"https://panel.lab"}`,
		`{"topic":"pendek"}`, `{"topic":"../../etc/passwd/aaaaaaaa"}`, `{"topic":"spasi spasi spasi spasi"}`,
		`{"min":"semua"}`, `{"enabled":true}`, `{}`,
	}
	for _, b := range bad {
		if code, _ := o.Post("/api/notify", b); code != 400 {
			t.Errorf("%s should give 400, got %d", b, code)
		}
	}
	if code, b := o.Post("/api/notify", `{"server":"https://ntfy.example.com","topic":"`+topic+`","min":"warn","enabled":true}`); code != 200 {
		t.Fatalf("a valid configuration was rejected: %d %s", code, b)
	}
}

func TestNotifyTestEndpointSendsAndNeedsTopic(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	f := newFakeNtfy(t)
	overview.SetNotifyHTTP(o.App, f.srv.Client(), true)
	if code, _ := o.Post("/api/notify/test", `{}`); code != 400 {
		t.Fatalf("should give 400 without a topic: %d", code)
	}
	o.Stepup()
	o.Post("/api/notify", `{"server":"`+f.srv.URL+`","topic":"`+topic+`"}`)
	code, body := o.Post("/api/notify/test", `{}`)
	if code != 200 || !strings.Contains(body, `"ok":true`) {
		t.Fatalf("%d %s", code, body)
	}
	m := f.last()
	if m.Path != "/"+topic || m.Priority != "default" || m.Tags != "bell" || !strings.Contains(m.Title, "uji notifikasi") {
		t.Fatalf("%+v", m)
	}
}

func TestAlertsHintIsHonestAboutOutgoingMessages(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	hint := func() string {
		var r struct{ Notify string }
		_ = json.Unmarshal(o.Do("GET", "/api/alerts", "", o.Cookie, "", nil).Body.Bytes(), &r)
		return r.Notify
	}
	if h := hint(); !strings.Contains(h, "tidak ada pesan keluar") {
		t.Fatalf("before it is turned on: %q", h)
	}
	f := newFakeNtfy(t)
	overview.SetNotifyHTTP(o.App, f.srv.Client(), true)
	o.Stepup()
	o.Post("/api/notify", `{"server":"`+f.srv.URL+`","topic":"`+topic+`","enabled":true}`)
	if h := hint(); strings.Contains(h, "tidak ada pesan keluar") || !strings.Contains(h, "ponsel") {
		t.Fatalf("once turned on, the note must no longer say that no messages go out: %q", h)
	}
}

// Two independent guards: the list of routes forbidden to tokens (TokenAllowed) and AdminOnly/HumanOnly in the handler. A test over HTTP only sees one of them
// refuse, so the first guard is tested directly.
func TestTokenAllowedBlocksNotifyRoutes(t *testing.T) {
	for _, c := range [][2]string{{"GET", "/api/notify"}, {"POST", "/api/notify"}, {"POST", "/api/notify/test"}} {
		if core.TokenAllowed(c[0], c[1]) {
			t.Errorf("%s %s must not be callable with an API token", c[0], c[1])
		}
	}
	if !core.TokenAllowed("GET", "/api/hw") || !core.TokenAllowed("GET", "/api/netmon") {
		t.Error("read-only monitoring data should still be allowed for a token")
	}
}

func TestAlertsEndpointExposesNotifyCode(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	w := o.Do("GET", "/api/alerts", "", o.Cookie, "", nil)
	if !strings.Contains(w.Body.String(), `"notify_code":"panel"`) {
		t.Fatalf("notify_code panel is missing: %s", w.Body.String())
	}
}
