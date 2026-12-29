package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// A command of only spaces passes the character pattern, and used to make the handler panic (connection dropped without an answer).
func TestTaskCommandOfOnlySpacesIsRefusedNotAPanic(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	for _, typ := range []string{"cmd", "php", "node", "python"} {
		for _, kind := range []string{"worker", "job"} {
			body := `{"name":"a","dir":"` + o.Home + `/Developer/proj","type":"` + typ + `","cmd":"   "}`
			if c, b := o.Post("/api/tasks/"+kind, body); c != 400 || !strings.Contains(b, "error") {
				t.Fatalf("%s %s: %d %s", kind, typ, c, b)
			}
		}
	}
	if strings.Contains(o.Calls(), "[add]") {
		t.Fatalf("lab must not be called: %s", o.Calls())
	}
}

// What the panel shows must be the same as what `macpanel worker list` prints, also for long names and a broken plist.
func TestTaskListReadsTheRowsLabPrints(t *testing.T) {
	long := strings.Repeat("a", 39) // core.Scrub masks exactly 40 letters as a token
	o := testenv.NewOpsEnv(t, `cat <<'X'
NAMA                     STATUS        PID     EXIT  JADWAL/CMD
`+long+`  jalan         4242    0     -	php artisan queue:work
rusak                    tidak dimuat  -       -     -	plist tidak terbaca
lama                     nonaktif      -       -     tiap 5m	/bin/echo x
X`)
	_, b := o.GetJSON("/api/tasks/worker")
	for _, want := range []string{`"name":"` + long + `","status":"jalan","pid":"4242"`, `"name":"rusak","status":"tidak dimuat"`, `"cmd":"plist tidak terbaca"`, `"name":"lama","status":"nonaktif"`, `"schedule":"tiap 5m"`} {
		if !strings.Contains(b, want) {
			t.Errorf("no %s in %s", want, b)
		}
	}
}
