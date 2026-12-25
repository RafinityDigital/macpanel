package server_test

import (
	"encoding/json"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const idlePath = "/api/security/session-idle"

func TestSessionIdleNeedsAdminPasswordAndAKnownChoice(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if c, b := o.Post(idlePath, `{"minutes":60}`); c != 403 || !strings.Contains(b, "password_reverification_required") {
		t.Fatalf("without re-entering the password: %d %s", c, b)
	}
	o.Stepup()
	for _, bad := range []string{`{"minutes":45}`, `{"minutes":0}`, `{"minutes":-1}`, `{"minutes":1000000}`, `{}`} {
		if c, b := o.Post(idlePath, bad); c != 400 || !strings.Contains(b, "err.auth.idle_choice") {
			t.Errorf("%s: %d %s", bad, c, b)
		}
	}
	if o.App.Store.IdleTTL() != store.DefaultIdle {
		t.Fatalf("the rejected request changed the limit to %s", o.App.Store.IdleTTL())
	}
	tok, _ := o.MkToken("full")
	if c, _ := o.Bearer("POST", idlePath, `{"minutes":60}`, tok); c != 403 {
		t.Errorf("an API token can change the session length: %d", c)
	}
	// read-only account
	if !o.App.Store.CreateAccount("tamu", "x", []byte{0}, "viewer", o.Now().Unix()) {
		t.Fatal("account")
	}
	u := o.App.Store.GetUser("tamu")
	_, _ = o.App.Store.DB.Exec("UPDATE users SET must_change=0 WHERE id=?", u.ID)
	ck, ss := o.App.Store.NewSession(u.ID, "full", o.Now())
	o.App.Store.SetStepUp(ss.ID, o.Now().Add(time.Hour))
	if c, b := o.As(ck, ss.CSRF, "POST", idlePath, `{"minutes":60}`); c != 403 {
		t.Errorf("read-only account: %d %s", c, b)
	}
	if c, b := o.Post(idlePath, `{"minutes":60}`); c != 200 || !strings.Contains(b, `"idle_minutes":60`) {
		t.Fatalf("sah: %d %s", c, b)
	}
	found := false
	for _, r := range o.App.Store.RecentAudit(20) {
		found = found || (r.Action == "session_idle" && r.Detail == "30 -> 60 menit" && r.User == "admin")
	}
	if !found {
		t.Error("the change was not recorded in the activity log")
	}
}

// A new limit applies to the sessions already running, on any account, and the UI reads it from any response.
func TestSessionIdleAppliesToRunningSessionsOfEveryAccount(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if !o.App.Store.CreateAccount("tamu", "x", []byte{0}, "viewer", o.Now().Unix()) {
		t.Fatal("account")
	}
	u := o.App.Store.GetUser("tamu")
	_, _ = o.App.Store.DB.Exec("UPDATE users SET must_change=0 WHERE id=?", u.ID)
	guest, _ := o.App.Store.NewSession(u.ID, "full", o.Now())
	idle := func(ck string, sec int) (int, string, string) {
		w := o.Do("GET", "/api/me/sessions", "", ck, "", map[string]string{"X-Idle": strconv.Itoa(sec)})
		return w.Code, w.Header().Get("X-Idle-Limit"), w.Body.String()
	}
	if c, lim, _ := idle(guest, 0); c != 200 || lim != "1800" {
		t.Fatalf("default: %d %q", c, lim)
	}
	o.Stepup()
	if c, b := o.Post(idlePath, `{"minutes":15}`); c != 200 {
		t.Fatalf("save: %d %s", c, b)
	}
	o.Advance(14 * time.Minute)
	c, lim, body := idle(guest, 14*60)
	var got struct {
		Idle    int   `json:"idle_minutes"`
		Choices []int `json:"idle_choices"`
	}
	if json.Unmarshal([]byte(body), &got) != nil || c != 200 || lim != "900" || got.Idle != 15 || len(got.Choices) != len(store.IdleChoices) {
		t.Fatalf("another session does not see the new limit: %d %q %s", c, lim, body)
	}
	o.Advance(time.Minute)
	if c, _, _ := idle(guest, 15*60); c != 401 {
		t.Fatalf("the session of another account did not end at the new limit: %d", c)
	}
}

func TestTwelveHourIdleStillEndsAtTheAbsoluteLimit(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	if c, b := o.Post(idlePath, `{"minutes":720}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	start := o.Now()
	for o.Now().Sub(start) < store.AbsTTL-time.Hour {
		o.Advance(time.Hour)
		w := o.Do("GET", "/api/me", "", o.Cookie, "", nil)
		if w.Code != 200 {
			t.Fatalf("ended after %s", o.Now().Sub(start))
		}
		if left := w.Header().Get("X-Session-Left"); left != strconv.Itoa(int((store.AbsTTL - o.Now().Sub(start)).Seconds())) {
			t.Fatalf("session time left after %s: %q", o.Now().Sub(start), left)
		}
	}
	o.SetNow(start.Add(store.AbsTTL))
	if w := o.Do("GET", "/api/me", "", o.Cookie, "", nil); w.Code != 401 {
		t.Fatalf("absolute limit: %d", w.Code)
	}
}

// The session limit headers are only for browser sessions that are fully logged in.
func TestSessionHeadersOnlyForSignedInBrowsers(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	tok, _ := o.MkToken("read")
	for name, h := range map[string]map[string]string{"tanpa sesi": nil, "token API": {"Authorization": "Bearer " + tok}} {
		w := o.Do("GET", "/api/me", "", "", "", h)
		if v := w.Header().Get("X-Idle-Limit") + w.Header().Get("X-Session-Left"); v != "" {
			t.Errorf("%s: %q", name, v)
		}
	}
}

// A long job belongs to the server, not to the session: a session that ends halfway does not stop it, and its result can be read after logging in again.
func TestLongJobOutlivesTheSession(t *testing.T) {
	o := testenv.NewP3Env(t)
	o.App.StartAsync(&store.Session{User: "lain"}, "", "tahan", "", []string{"update", "apply", "zz-slow"}, "") // holds up the queue for 2 seconds
	c, b := o.Post("/api/php/8.4/install", `{}`)
	if c != 202 {
		t.Fatalf("start: %d %s", c, b)
	}
	id := testenv.JobID(t, b)
	if _, err := o.App.Store.DB.Exec("UPDATE sessions SET last_seen=0"); err != nil { // not touched for a long time
		t.Fatal(err)
	}
	if w := o.Do("GET", "/api/me", "", o.Cookie, "", nil); w.Code != 401 {
		t.Fatalf("the session should have ended: %d", w.Code)
	}
	if j := o.App.Store.GetJob(id); j.Status != store.JobQueued && j.Status != "berjalan" {
		t.Fatalf("the session ended after the job had finished (%s): this test proves nothing", j.Status)
	}
	if j := o.WaitJob(id); j.Status != "ok" || !strings.Contains(j.Output, "ok php install") {
		t.Fatalf("the job was interrupted: %+v", j)
	}
	ck, _, _ := o.Login(o.Code(1))
	w := o.Do("GET", "/api/jobs/"+strconv.FormatInt(id, 10), "", ck, "", nil)
	if w.Code != 200 || !strings.Contains(w.Body.String(), "ok php install") {
		t.Fatalf("the result cannot be read after logging in again: %d %s", w.Code, w.Body)
	}
}
