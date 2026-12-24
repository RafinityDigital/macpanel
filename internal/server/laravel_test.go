package server_test

import (
	"encoding/json"
	"path/filepath"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestLaravelDetectEndpoint(t *testing.T) {
	o := testenv.NewP3Env(t)
	w := o.Do("GET", "/api/laravel", "", o.Cookie, "", nil)
	var out struct {
		Projects []struct {
			Site     string
			Schedule struct{ State, Name string }
			Queue    struct{ State, Connection string }
		}
	}
	if w.Code != 200 || json.Unmarshal(w.Body.Bytes(), &out) != nil || len(out.Projects) != 1 {
		t.Fatalf("laravel: %d %s", w.Code, w.Body)
	}
	p := out.Projects[0]
	if p.Site != "demo" || p.Schedule.State != "recommended" || p.Schedule.Name != "demo-scheduler" || p.Queue.State != "sync" || p.Queue.Connection != "sync" {
		t.Fatalf("isi: %+v", p)
	}
	if w := o.Do("GET", "/api/laravel", "", "", "", nil); w.Code == 200 {
		t.Fatalf("tanpa login harus ditolak: %d", w.Code)
	}
	if w := o.Do("POST", "/api/laravel", "{}", o.Cookie, o.Csrf, nil); w.Code == 200 {
		t.Fatalf("POST tidak boleh diterima: %d", w.Code)
	}
}

// Badan permintaan yang disusun UI (laravelModel.createRequest) harus lolos validator dan sampai ke lab dengan argumen yang benar.
func TestLaravelSuggestionRequestsAreAcceptedAsSent(t *testing.T) {
	o := testenv.NewP3Env(t)
	dir := filepath.Join(o.Home, "Developer/proj")
	cases := []struct{ path, body, argv string }{
		{"/api/tasks/job", `{"name":"demo-scheduler","dir":"` + dir + `","type":"php","cmd":"php artisan schedule:run","php":"8.3","every":"1m"}`,
			"CALL:[job][add][demo-scheduler][--type][php][--dir][" + dir + "][--cmd][php artisan schedule:run][--php][8.3][--every][1m]"},
		{"/api/tasks/worker", `{"name":"demo-queue","dir":"` + dir + `","type":"php","cmd":"php artisan queue:work --tries=3 --sleep=3 --max-time=3600","php":"8.3","procs":1}`,
			"CALL:[worker][add][demo-queue][--type][php][--dir][" + dir + "][--cmd][php artisan queue:work --tries=3 --sleep=3 --max-time=3600][--php][8.3]"},
		{"/api/tasks/worker", `{"name":"demo-horizon","dir":"` + dir + `","type":"php","cmd":"php artisan horizon","procs":1}`,
			"CALL:[worker][add][demo-horizon][--type][php][--dir][" + dir + "][--cmd][php artisan horizon]"},
	}
	o.Stepup()
	for _, c := range cases {
		if code, b := o.Post(c.path, c.body); code != 200 {
			t.Fatalf("%s ditolak: %d %s", c.body, code, b)
		}
		if !strings.Contains(o.Calls(), c.argv) {
			t.Fatalf("argv tidak cocok.\nmau: %s\nada: %s", c.argv, o.Calls())
		}
	}
	// tanpa step-up ditolak dan lab tidak terpanggil
	o2 := testenv.NewP3Env(t)
	body2 := strings.ReplaceAll(cases[0].body, dir, filepath.Join(o2.Home, "Developer/proj"))
	if code, _ := o2.Post("/api/tasks/job", body2); code != 403 {
		t.Fatalf("tanpa step-up harus 403: %d", code)
	}
	if o2.Calls() != "" {
		t.Fatal("lab terpanggil tanpa step-up")
	}
}
