package server_test

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// The confirmation races against the automatic rollback (10 minutes at most). Queued behind a restore or an update, it would miss that deadline and the
// approved change would be undone.
func TestFirewallConfirmDoesNotWaitForLongJobs(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.App.Mu.Lock()
	done := make(chan int, 1)
	go func() {
		c, _ := o.Post("/api/firewall/confirm", `{}`)
		done <- c
	}()
	select {
	case c := <-done:
		o.App.Mu.Unlock()
		if c != 200 {
			t.Fatalf("confirm: %d", c)
		}
	case <-time.After(5 * time.Second):
		o.App.Mu.Unlock()
		<-done
		t.Fatal("the confirmation waits for another job to finish")
	}
}
