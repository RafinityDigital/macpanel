package server_test

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestPublicTimeLimit(t *testing.T) {
	o := testenv.ExtrasEnv(t)
	const on, set = "/api/sites/demo/public/on", "/api/sites/demo/public/time"
	if c, _ := o.Post(set, `{"forever":true}`); c == 200 {
		t.Fatal("keeping a site open longer needs the step-up")
	}
	o.Stepup()
	calls := o.Calls()
	for _, b := range []string{`{}`, `{"ttl_min":4}`, `{"ttl_min":1441}`, `{"ttl_min":-1}`, `{"ttl_min":60,"forever":true}`, `{"ttl_min":60,"x":1}`} {
		if c, body := o.Post(set, b); c != 400 {
			t.Errorf("%s: %d %s", b, c, body)
		}
	}
	if c, _ := o.Post("/api/sites/home/public/time", `{"ttl_min":60}`); c != 400 {
		t.Errorf("a system site: %d", c)
	}
	if c, _ := o.Post(on, `{"forever":true}`); c != 400 {
		t.Errorf("opening without the confirmation: %d", c)
	}
	if o.Calls() != calls {
		t.Fatalf("lab was called although the input was rejected: %s", o.Calls()[len(calls):])
	}
	for _, c := range [][3]string{{set, `{"ttl_min":480}`, "[public][ttl][demo][480]"}, {set, `{"forever":true}`, "[public][ttl][demo][0]"}, {on, `{"forever":true,"ack":true}`, "[public][on][demo][--ttl][0]"}} {
		if code, b := o.Post(c[0], c[1]); code != 200 || !strings.Contains(o.Calls(), c[2]) {
			t.Errorf("%s %s: %d %s", c[0], c[1], code, b)
		}
	}
}

func openSite(t *testing.T, a *core.App, name, url string, started, expires int64) {
	t.Helper()
	if err := os.MkdirAll(filepath.Join(a.Home, ".config/macminiops/public"), 0o700); err != nil {
		t.Fatal(err)
	}
	writeState(t, a.Home, "public/"+name+".json", fmt.Sprintf(`{"port":8450,"started":%d,"expires":%d,"url":"%s"}`, started, expires, url))
}

func TestOpenForeverReadsOnlyWhatItShould(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	openSite(t, o.App, "toko", "https://a-b.trycloudflare.com", 5, 0)
	openSite(t, o.App, "timed", "https://c-d.trycloudflare.com", 5, 99)
	openSite(t, o.App, "odd", "https://evil.example.com/x", 5, 0)
	writeState(t, o.App.Home, "public/broken.json", "{")
	writeState(t, o.App.Home, "public/old.json", `{"url":"https://a-b.trycloudflare.com"}`)
	writeState(t, o.App.Home, "public/Bad Name.json", `{"expires":0}`)
	got := fmt.Sprint(sites.OpenForever(o.App))
	if got != "[{odd  5 false false} {toko https://a-b.trycloudflare.com 5 false false}]" {
		t.Errorf("%s", got)
	}
}

// After a restart of the Mac the site is started again and the new address reaches the phone once and Alerts for a day.
func TestANewPublicAddressIsTold(t *testing.T) {
	n, _, _, _, env := setupNotify(t, "bad")
	app := testenv.AppOf(env)
	o := env.(interface {
		Now() time.Time
		Advance(time.Duration)
		Calls() string
	})
	tick := func(d time.Duration) { o.Advance(d); overview.PublicTick(app, o.Now()) }
	resumes := func() int { return strings.Count(o.Calls(), "[public][resume]") }
	shown := func() string {
		o.Advance(overview.AlertsTTL + time.Second)
		list, _ := overview.CurrentAlerts(app)
		for _, a := range list {
			if a.Code == "public.moved" {
				return a.Detail
			}
		}
		return ""
	}
	const first, second = "https://first-one.trycloudflare.com", "https://second-one.trycloudflare.com"
	tick(0)
	if resumes() != 0 {
		t.Error("nothing is open, so lab is not asked")
	}
	openSite(t, app, "toko", first, 100, 0)
	tick(time.Minute)
	tick(time.Minute)
	if resumes() != 1 || n.f.n() != 0 || shown() != "" {
		t.Errorf("the user opened it and saw the address: %d resumes, %d messages, %q", resumes(), n.f.n(), shown())
	}
	openSite(t, app, "toko", "", 100, 0)
	tick(6 * time.Minute)
	if resumes() != 2 || n.f.n() != 0 {
		t.Errorf("without an address there is nothing to tell: %d resumes, %d messages", resumes(), n.f.n())
	}
	n.f.setCode(500)
	openSite(t, app, "toko", second, 100, 0)
	tick(time.Minute)
	tick(time.Minute)
	if n.f.n() != 1 {
		t.Errorf("after a failure it waits before trying again: %d", n.f.n())
	}
	n.f.setCode(200)
	tick(6 * time.Minute)
	tick(6 * time.Minute)
	if m := n.f.last(); n.f.n() != 2 || !strings.Contains(m.Title, "toko") || !strings.Contains(m.Body, second) {
		t.Errorf("one message with the new address: %d %+v", n.f.n(), m)
	}
	if !strings.Contains(shown(), second) {
		t.Errorf("not in Alerts: %q", shown())
	}
	o.Advance(25 * time.Hour)
	if shown() != "" {
		t.Error("the alert must go away by itself")
	}
	// Closed and opened again by the user: another address, but no news.
	openSite(t, app, "toko", first, 900, 0)
	tick(time.Minute)
	if n.f.n() != 2 || shown() != "" {
		t.Errorf("%d messages, %q", n.f.n(), shown())
	}
}
