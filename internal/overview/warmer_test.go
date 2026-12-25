package overview

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// While the warmer computes, a request to /api/alerts gets the previous result without waiting for the lock.
func TestWarmAlertsSkipsWhileRefreshingAndKeepsCache(t *testing.T) {
	a := &core.App{}
	al := core.Local[alState](a, "alerts")
	now := time.Unix(1_800_000_000, 0)
	a.Now = func() time.Time { return now }
	al.cache, al.at, al.refreshing = []Alert{{ID: "lama"}}, now, true
	done := make(chan struct{})
	go func() { warmAlerts(a); close(done) }() // refreshing=true: must return at once without computing
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("warmAlerts must not wait while another computation is running")
	}
	got, at := CurrentAlerts(a)
	if len(got) != 1 || got[0].ID != "lama" || !at.Equal(now) {
		t.Fatalf("a cache that is still fresh should be used as it is: %+v %v", got, at)
	}
}
