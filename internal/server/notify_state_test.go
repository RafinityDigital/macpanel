package server_test

import (
	"errors"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// An alert that drops from "important" to "warning" is still active: do not send "recovered, no longer active".
func TestNotifyALoweredLevelIsNotARecovery(t *testing.T) {
	n, tick, _, _, _ := setupNotify(t, "bad")
	tick(50)
	tick(97)
	tick(97)
	tick(88) // still above the warning limit
	tick(88)
	if n.f.n() != 1 {
		t.Fatalf("still active, it only eased: %+v", n.f.last())
	}
	tick(97) // up again: the same event, already sent
	tick(97)
	if n.f.n() != 1 {
		t.Fatalf("going up and down around the limit must not flood: %d", n.f.n())
	}
	tick(50)
	if n.f.n() != 2 || !strings.HasPrefix(n.f.last().Title, "MacPanel pulih:") {
		t.Fatalf("a real recovery: %d %+v", n.f.n(), n.f.last())
	}
}

func TestNotifyRaisingTheMinimumDoesNotClaimRecovery(t *testing.T) {
	n, tick, post, _, _ := setupNotify(t, "warn")
	tick(50)
	tick(88)
	tick(88)
	if n.f.n() != 1 {
		t.Fatalf("precondition: %d", n.f.n())
	}
	if c, b := post("/api/notify", `{"min":"bad"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	tick(88)
	tick(88)
	if n.f.n() != 1 {
		t.Fatalf("changing a setting does not fix the temperature: %+v", n.f.last())
	}
	tick(97)
	if n.f.n() != 2 || n.f.last().Priority != "high" {
		t.Fatalf("getting worse should still be sent: %d %+v", n.f.n(), n.f.last())
	}
}

// The internet drops just when an important message is waiting. Failed attempts used to count against the quota of 12 messages per hour, so the message was
// held back for up to an hour after the internet came back.
func TestNotifyFailedAttemptsDoNotUseUpTheHourlyLimit(t *testing.T) {
	n, tick, _, _, _ := setupNotify(t, "bad")
	tick(50)
	n.f.setCode(503)
	for i := 0; i < 25; i++ {
		tick(97)
	}
	n.f.setCode(200)
	before := n.f.n()
	tick(97)
	if n.f.n() != before+1 {
		t.Fatalf("should be sent as soon as the server is back: %d -> %d", before, n.f.n())
	}
	tick(97)
	if n.f.n() != before+1 {
		t.Fatal("only once")
	}
}

// Turned off and on again = turned on for the first time: no stale "recovered" and no flood of what already exists.
func TestNotifyTurnedOnAgainStartsFromASilentBaseline(t *testing.T) {
	n, tick, post, _, _ := setupNotify(t, "bad")
	tick(50)
	tick(97)
	tick(97)
	if c, _ := post("/api/notify", `{"enabled":false}`); c != 200 {
		t.Fatal("turn off")
	}
	tick(50) // recovers while turned off
	tick(50)
	if c, _ := post("/api/notify", `{"enabled":true}`); c != 200 {
		t.Fatal("turn on")
	}
	tick(50)
	tick(50)
	if n.f.n() != 1 {
		t.Fatalf("stale message: %+v", n.f.last())
	}
	if c, _ := post("/api/notify", `{"enabled":true,"min":"bad"}`); c != 200 { // saving the settings again does not count as turning on
		t.Fatal("save again")
	}
	tick(97)
	tick(97)
	if n.f.n() != 2 {
		t.Fatalf("a new one should still be sent: %d", n.f.n())
	}
}

// stuckNtfy: an ntfy server that accepts a connection and then stays silent.
type stuckNtfy struct{ got, release chan struct{} }

func (s stuckNtfy) RoundTrip(*http.Request) (*http.Response, error) {
	s.got <- struct{}{}
	<-s.release
	return nil, errors.New("timeout")
}

// The Notifications page must stay readable while the ntfy server does not answer, and trying a dead server once per minute is enough.
func TestNotifySettingsStayReadableWhileAMessageIsStuck(t *testing.T) {
	_, tick, _, get, oi := setupNotify(t, "bad")
	a := testenv.AppOf(oi)
	tick(50)
	tick(97)
	s := stuckNtfy{make(chan struct{}, 9), make(chan struct{})}
	overview.SetNotifyHTTP(a, &http.Client{Transport: s}, true)
	done := make(chan struct{})
	now := a.Now().Add(time.Minute)
	go func() { defer close(done); overview.NotifyTick(a, now) }()
	<-s.got
	read := make(chan struct{})
	go func() { get(); close(read) }()
	select {
	case <-read:
	case <-time.After(3 * time.Second):
		t.Error("the Notifications page waits for the delivery to finish")
	}
	close(s.release)
	<-done
}
