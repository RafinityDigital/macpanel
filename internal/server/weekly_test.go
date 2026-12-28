package server_test

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// to moves the clock of the test to the next given weekday and hour.
func to(o interface {
	Now() time.Time
	Advance(time.Duration)
}, day time.Weekday, hour int) {
	n := o.Now()
	t := time.Date(n.Year(), n.Month(), n.Day(), hour, 0, 0, 0, n.Location())
	for t.Weekday() != day || !t.After(n) {
		t = t.AddDate(0, 0, 1)
	}
	o.Advance(t.Sub(n))
}

func TestWeeklySummary(t *testing.T) {
	n, _, post, _, env := setupNotify(t, "bad")
	o := env.(interface {
		Now() time.Time
		Advance(time.Duration)
	})
	app := testenv.AppOf(env)
	tick := func() { overview.WeeklyTick(app, o.Now()) }
	tick()
	if n.f.n() != 0 {
		t.Fatal("off by default")
	}
	for _, bad := range []string{`{}`, `{"on":true,"day":7,"hour":8}`, `{"on":true,"day":1,"hour":24}`, `{"on":true,"day":-1,"hour":8}`} {
		if c, b := post("/api/notify/weekly", bad); c != 400 {
			t.Errorf("%s: %d %s", bad, c, b)
		}
	}
	if c, b := post("/api/notify/weekly", `{"on":true,"day":1,"hour":8}`); c != 200 || !strings.Contains(b, `"sent":0`) {
		t.Fatalf("%d %s", c, b)
	}
	tick()
	if n.f.n() != 0 {
		t.Fatal("turning it on must not catch up the hour that has passed")
	}
	to(o, time.Monday, 7)
	tick()
	if n.f.n() != 0 {
		t.Fatal("too early")
	}
	to(o, time.Monday, 8)
	n.f.setCode(500)
	tick()
	tick()
	if n.f.n() != 1 {
		t.Fatalf("after a failure it waits before trying again: %d", n.f.n())
	}
	n.f.setCode(200)
	o.Advance(16 * time.Minute)
	tick()
	tick()
	if n.f.n() != 2 {
		t.Fatalf("one message a week: %d", n.f.n())
	}
	m := n.f.last()
	if !strings.Contains(m.Title, "ringkasan mingguan") || strings.Count(m.Body, "\n") < 2 || m.Tags != "calendar" {
		t.Errorf("%+v", m)
	}
	for _, secret := range []string{app.Home, topic, "push.week"} {
		if strings.Contains(m.Body, secret) {
			t.Errorf("%q in the message: %s", secret, m.Body)
		}
	}
	// The Mac was off for the whole of the next Monday: the summary comes on Tuesday, once.
	to(o, time.Tuesday, 6)
	o.Advance(7 * 24 * time.Hour)
	tick()
	tick()
	if n.f.n() != 3 {
		t.Errorf("a missed summary is sent once: %d", n.f.n())
	}
}

func TestWeeklySendNowNeedsAChannel(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	if c, b := o.Post("/api/notify/weekly/send", `{}`); c != 400 || !strings.Contains(b, "ntfy") {
		t.Errorf("%d %s", c, b)
	}
	n, _, post, _, env := setupNotify(t, "bad")
	var v struct {
		Sent        int64
		Title, Body string
		Channel     bool
	}
	read := func(path string) {
		t.Helper()
		if c, b := env.(interface{ GetJSON(string) (int, string) }).GetJSON(path); c != 200 || json.Unmarshal([]byte(b), &v) != nil {
			t.Fatalf("%d %s", c, b)
		}
	}
	if read("/api/notify/weekly?preview=1"); v.Title == "" || v.Body == "" || v.Sent != 0 || !v.Channel || n.f.n() != 0 {
		t.Errorf("a preview shows the message and sends nothing: %+v, %d sent", v, n.f.n())
	}
	if c, b := post("/api/notify/weekly/send", `{}`); c != 200 || !strings.Contains(b, `"ok":true`) || n.f.n() != 1 {
		t.Errorf("%d %s", c, b)
	}
	if read("/api/notify/weekly"); v.Sent == 0 {
		t.Error("the time it was sent is not shown")
	}
}
