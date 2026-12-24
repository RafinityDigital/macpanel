package overview

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// Selama warmer menghitung, request /api/alerts mendapat hasil sebelumnya tanpa menunggu kunci.
func TestWarmAlertsSkipsWhileRefreshingAndKeepsCache(t *testing.T) {
	a := &core.App{}
	al := core.Local[alState](a, "alerts")
	now := time.Unix(1_800_000_000, 0)
	a.Now = func() time.Time { return now }
	al.cache, al.at, al.refreshing = []Alert{{ID: "lama"}}, now, true
	done := make(chan struct{})
	go func() { warmAlerts(a); close(done) }() // refreshing=true: harus langsung kembali tanpa menghitung
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("warmAlerts tidak boleh menunggu saat perhitungan lain berjalan")
	}
	got, at := CurrentAlerts(a)
	if len(got) != 1 || got[0].ID != "lama" || !at.Equal(now) {
		t.Fatalf("cache yang masih segar harus dipakai apa adanya: %+v %v", got, at)
	}
}
