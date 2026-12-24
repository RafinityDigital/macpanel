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

// Peringatan yang turun dari "penting" ke "peringatan" masih aktif: jangan kirim "pulih, sudah tidak aktif".
func TestNotifyALoweredLevelIsNotARecovery(t *testing.T) {
	n, tick, _, _, _ := setupNotify(t, "bad")
	tick(50)
	tick(97)
	tick(97)
	tick(88) // masih di atas batas peringatan
	tick(88)
	if n.f.n() != 1 {
		t.Fatalf("masih aktif, hanya mereda: %+v", n.f.last())
	}
	tick(97) // naik lagi: kejadian yang sama, sudah pernah dikirim
	tick(97)
	if n.f.n() != 1 {
		t.Fatalf("naik-turun di sekitar batas tidak boleh membanjiri: %d", n.f.n())
	}
	tick(50)
	if n.f.n() != 2 || !strings.HasPrefix(n.f.last().Title, "MacPanel pulih:") {
		t.Fatalf("pulih sungguhan: %d %+v", n.f.n(), n.f.last())
	}
}

func TestNotifyRaisingTheMinimumDoesNotClaimRecovery(t *testing.T) {
	n, tick, post, _, _ := setupNotify(t, "warn")
	tick(50)
	tick(88)
	tick(88)
	if n.f.n() != 1 {
		t.Fatalf("prasyarat: %d", n.f.n())
	}
	if c, b := post("/api/notify", `{"min":"bad"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	tick(88)
	tick(88)
	if n.f.n() != 1 {
		t.Fatalf("mengubah setelan tidak memperbaiki suhu: %+v", n.f.last())
	}
	tick(97)
	if n.f.n() != 2 || n.f.last().Priority != "high" {
		t.Fatalf("memburuk tetap dikirim: %d %+v", n.f.n(), n.f.last())
	}
}

// Internet putus justru saat pesan penting menunggu. Percobaan yang gagal dulu ikut menghabiskan jatah 12 pesan per jam, jadi pesannya tertahan
// sampai satu jam setelah internet kembali.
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
		t.Fatalf("harus terkirim begitu server kembali: %d -> %d", before, n.f.n())
	}
	tick(97)
	if n.f.n() != before+1 {
		t.Fatal("sekali saja")
	}
}

// Dimatikan lalu dinyalakan lagi = penyalaan pertama: tanpa "pulih" basi dan tanpa membanjiri yang sudah ada.
func TestNotifyTurnedOnAgainStartsFromASilentBaseline(t *testing.T) {
	n, tick, post, _, _ := setupNotify(t, "bad")
	tick(50)
	tick(97)
	tick(97)
	if c, _ := post("/api/notify", `{"enabled":false}`); c != 200 {
		t.Fatal("matikan")
	}
	tick(50) // pulih selama dimatikan
	tick(50)
	if c, _ := post("/api/notify", `{"enabled":true}`); c != 200 {
		t.Fatal("nyalakan")
	}
	tick(50)
	tick(50)
	if n.f.n() != 1 {
		t.Fatalf("pesan basi: %+v", n.f.last())
	}
	if c, _ := post("/api/notify", `{"enabled":true,"min":"bad"}`); c != 200 { // menyimpan ulang setelan bukan penyalaan
		t.Fatal("simpan ulang")
	}
	tick(97)
	tick(97)
	if n.f.n() != 2 {
		t.Fatalf("yang baru tetap dikirim: %d", n.f.n())
	}
}

// stuckNtfy: server ntfy yang menerima sambungan lalu diam.
type stuckNtfy struct{ got, release chan struct{} }

func (s stuckNtfy) RoundTrip(*http.Request) (*http.Response, error) {
	s.got <- struct{}{}
	<-s.release
	return nil, errors.New("timeout")
}

// Halaman Notifikasi harus tetap terbaca saat server ntfy tidak menjawab, dan satu server mati cukup dicoba sekali per menit.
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
		t.Error("halaman Notifikasi menunggu pengiriman selesai")
	}
	close(s.release)
	<-done
}
