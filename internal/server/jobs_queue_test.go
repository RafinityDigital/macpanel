package server_test

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Two long actions share one lock: the second must show as "antre" while the first runs, the live output must be readable before the end, and /api/jobs/active
// must list both.
func TestAsyncJobsQueueRunAndShowLiveOutput(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$1" in
slow) echo "Downloading layer 1"; sleep 4; echo "selesai A";;
quick) echo "selesai B";;
esac`)
	o.App.LongTimeout = 20 * time.Second
	ss := &store.Session{User: "tester"}
	a := o.App.StartAsync(ss, "127.0.0.1", "docker_app_install", "alpha", []string{"slow"}, "")
	// give the first goroutine time to take the lock before the second job is created
	deadline := time.Now().Add(5 * time.Second)
	for o.App.Store.GetJob(a).Status != "berjalan" {
		if time.Now().After(deadline) {
			t.Fatal("job A never ran")
		}
		time.Sleep(20 * time.Millisecond)
	}
	b := o.App.StartAsync(ss, "127.0.0.1", "docker_app_install", "beta", []string{"quick"}, "")
	time.Sleep(200 * time.Millisecond)
	if j := o.App.Store.GetJob(b); j.Status != "antre" || j.Started != 0 {
		t.Fatalf("job B should be queued while A runs: %+v", j)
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
		t.Fatalf("now is missing or wrong: %d", act.Now)
	}
	if act.Jobs[0].Status != "berjalan" || act.Jobs[1].Status != "antre" {
		t.Fatalf("status active: %+v", act.Jobs)
	}

	// live output appears (a tick every 2 s) while A is still running
	live := false
	for i := 0; i < 60 && !live; i++ {
		j := o.App.Store.GetJob(a)
		live = j.Status == "berjalan" && strings.Contains(j.Output, "Downloading layer 1")
		time.Sleep(100 * time.Millisecond)
	}
	if !live {
		t.Fatalf("the live output did not appear: %+v", o.App.Store.GetJob(a))
	}

	ja, jb := o.WaitJob(a), o.WaitJob(b)
	if ja.Status != "ok" || jb.Status != "ok" || !strings.Contains(ja.Output, "selesai A") || !strings.Contains(jb.Output, "selesai B") {
		t.Fatalf("final result: %+v %+v", ja, jb)
	}
	if jb.Started < ja.Ended {
		t.Fatalf("B started (%d) before A finished (%d)", jb.Started, ja.Ended)
	}
	if ja.Ended < ja.Started || ja.Started < ja.At {
		t.Fatalf("order of the times of A: %+v", ja)
	}

	w = o.Do("GET", "/api/jobs/active", "", o.Cookie, "", nil)
	if !strings.Contains(w.Body.String(), `"jobs":[]`) {
		t.Fatalf("should be empty and not null when all is done: %s", w.Body)
	}
	w = o.Do("GET", "/api/jobs?limit=10", "", o.Cookie, "", nil)
	if strings.Contains(w.Body.String(), "selesai A") {
		t.Fatalf("the list must not carry the output: %s", w.Body)
	}
	if !strings.Contains(w.Body.String(), `"size":`) || !strings.Contains(w.Body.String(), `"ended":`) {
		t.Fatalf("the list should contain size and ended: %s", w.Body)
	}
	if w := o.Do("GET", "/api/jobs/active", "", "", "", nil); w.Code == 200 {
		t.Fatalf("active without login should be rejected: %d", w.Code)
	}
}
