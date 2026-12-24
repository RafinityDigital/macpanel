package server_test

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Konfirmasi berpacu dengan pengembalian otomatis (10 menit paling lama). Bila antre di belakang pemulihan atau pembaruan, batas waktunya
// lewat dan perubahan yang sudah disetujui dibatalkan.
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
		t.Fatal("konfirmasi menunggu pekerjaan lain selesai")
	}
}
