package server_test

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Dua aksi panjang berbagi satu kunci: yang kedua harus tampil "antre" selama yang pertama jalan,
// keluaran sementara harus terbaca sebelum selesai, dan /api/jobs/active memuat keduanya.
func TestAsyncJobsQueueRunAndShowLiveOutput(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$1" in
slow) echo "Downloading layer 1"; sleep 4; echo "selesai A";;
quick) echo "selesai B";;
esac`)
	o.App.LongTimeout = 20 * time.Second
	ss := &store.Session{User: "tester"}
	a := o.App.StartAsync(ss, "127.0.0.1", "docker_app_install", "alpha", []string{"slow"}, "")
	// beri waktu goroutine pertama mengambil kunci sebelum job kedua dibuat
	deadline := time.Now().Add(5 * time.Second)
	for o.App.Store.GetJob(a).Status != "berjalan" {
		if time.Now().After(deadline) {
			t.Fatal("job A tidak pernah berjalan")
		}
		time.Sleep(20 * time.Millisecond)
	}
	b := o.App.StartAsync(ss, "127.0.0.1", "docker_app_install", "beta", []string{"quick"}, "")
	time.Sleep(200 * time.Millisecond)
	if j := o.App.Store.GetJob(b); j.Status != "antre" || j.Started != 0 {
		t.Fatalf("job B harus antre selama A jalan: %+v", j)
	}

	w := o.Do("GET", "/api/jobs/active", "", o.Cookie, "", nil)
	var act struct {
		Jobs []store.JobRow
		Now  int64
	}
	if w.Code != 200 || json.Unmarshal(w.Body.Bytes(), &act) != nil || len(act.Jobs) != 2 || act.Jobs[0].ID != a || act.Jobs[1].ID != b {
		t.Fatalf("active: %d %s", w.Code, w.Body)
	}
	if act.Now < o.App.Store.GetJob(a).At {
		t.Fatalf("now tidak ada atau salah: %d", act.Now)
	}
	if act.Jobs[0].Status != "berjalan" || act.Jobs[1].Status != "antre" {
		t.Fatalf("status active: %+v", act.Jobs)
	}

	// keluaran sementara muncul (tick tiap 2 dtk) saat A masih berjalan
	live := false
	for i := 0; i < 60 && !live; i++ {
		j := o.App.Store.GetJob(a)
		live = j.Status == "berjalan" && strings.Contains(j.Output, "Downloading layer 1")
		time.Sleep(100 * time.Millisecond)
	}
	if !live {
		t.Fatalf("keluaran sementara tidak muncul: %+v", o.App.Store.GetJob(a))
	}

	ja, jb := o.WaitJob(a), o.WaitJob(b)
	if ja.Status != "ok" || jb.Status != "ok" || !strings.Contains(ja.Output, "selesai A") || !strings.Contains(jb.Output, "selesai B") {
		t.Fatalf("hasil akhir: %+v %+v", ja, jb)
	}
	if jb.Started < ja.Ended {
		t.Fatalf("B mulai (%d) sebelum A selesai (%d)", jb.Started, ja.Ended)
	}
	if ja.Ended < ja.Started || ja.Started < ja.At {
		t.Fatalf("urutan waktu A: %+v", ja)
	}

	w = o.Do("GET", "/api/jobs/active", "", o.Cookie, "", nil)
	if !strings.Contains(w.Body.String(), `"jobs":[]`) {
		t.Fatalf("setelah selesai harus kosong dan bukan null: %s", w.Body)
	}
	w = o.Do("GET", "/api/jobs?limit=10", "", o.Cookie, "", nil)
	if strings.Contains(w.Body.String(), "selesai A") {
		t.Fatalf("daftar tidak boleh membawa keluaran: %s", w.Body)
	}
	if !strings.Contains(w.Body.String(), `"size":`) || !strings.Contains(w.Body.String(), `"ended":`) {
		t.Fatalf("daftar harus memuat size dan ended: %s", w.Body)
	}
	if w := o.Do("GET", "/api/jobs/active", "", "", "", nil); w.Code == 200 {
		t.Fatalf("active tanpa login harus ditolak: %d", w.Code)
	}
}
