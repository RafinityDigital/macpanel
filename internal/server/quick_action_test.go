package server_test

import (
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Aksi cepat yang datang selagi aksi panjang berjalan dulu menunggu sampai selesai (bisa 30 menit) tanpa penjelasan, lalu tetap dijalankan walau halamannya
// sudah ditutup: situs terhapus lama setelah pemiliknya mengira tombolnya tidak bekerja.
func TestQuickActionGivesUpInsteadOfRunningLongAfterItWasAsked(t *testing.T) {
	old := core.QuickWait
	t.Cleanup(func() { core.QuickWait = old })
	core.QuickWait = 300 * time.Millisecond
	o := testenv.NewOpsEnv(t, `[ "$1 $2" = "update apply" ] && sleep 4; echo ok`)
	o.App.LongTimeout = 20 * time.Second
	o.Stepup()
	o.App.StartAsync(&store.Session{User: "admin", Role: "admin"}, "127.0.0.1", "update_apply", "semua", []string{"update", "apply"}, "")
	for !strings.Contains(o.Calls(), "[update][apply]") {
		time.Sleep(20 * time.Millisecond)
	}
	if c, b := o.Post("/api/sites/demo/remove", `{"confirm":"demo"}`); c != 422 || !strings.Contains(b, "tidak ada yang diubah") {
		t.Errorf("hapus: %d %s", c, b)
	}
	if c, b := o.Post("/api/sites/demo/auth/users", `{"user":"tim","password":"kata-sandi-1"}`); c != 409 || !strings.Contains(b, "err.core.busy") {
		t.Errorf("kata sandi dasar: %d %s", c, b)
	}
	o.App.BG.Wait()
	if strings.Contains(o.Calls(), "[remove]") {
		t.Error("situs tetap dihapus belakangan")
	}
	core.QuickWait = 5 * time.Second
	if c, b := o.Post("/api/sites/demo/remove", `{"confirm":"demo"}`); c != 200 {
		t.Errorf("setelah selesai harus jalan lagi: %d %s", c, b)
	}
}
