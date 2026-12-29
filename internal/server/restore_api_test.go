package server_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// An example key, not a real one: only its shape is valid.
var rsKey = "AGE-SECRET-KEY-1" + strings.Repeat("Q", 58)

const fakeRestore = `case "$1 $2" in
"restore list") printf '{"backups":[],"active":{"loc":"/Volumes/SSD - Ext","disk":"SSD - Ext","mounted":false},"running":false,"last":null}';;
"restore show") if [ "$5" = "/Volumes/Lepas" ]; then echo "macpanel: disk Lepas tidak terpasang. Colokkan disknya, lalu coba lagi" >&2; exit 1; fi; printf '{"id":"x","sites":[]}';;
"restore apply") echo "Selesai: 1 berhasil, 1 gagal."; echo "kunci $line"; exit 3;;
*) echo "ok $1 $2";;
esac`

func TestRestoreReadsListAndPlan(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeRestore)
	if code, body := o.GetJSON("/api/restore/backups"); code != 200 || !strings.Contains(body, `"mounted":false`) {
		t.Fatalf("list: %d %s", code, body)
	}
	if code, body := o.GetJSON("/api/restore/plan?loc=internal&name=20260101-020000&lang=en"); code != 200 || !strings.Contains(body, `"sites":[]`) {
		t.Fatalf("plan: %d %s", code, body)
	}
	if !strings.Contains(o.Calls(), "[restore][show][20260101-020000][--loc][internal][--lang][en]") {
		t.Fatalf("wrong arguments: %q", o.Calls())
	}
	if code, body := o.GetJSON("/api/restore/plan?loc=/Volumes/Lepas&name=20260101-020000"); code != 422 || !strings.Contains(body, "Colokkan disknya") {
		t.Fatalf("the reason from lab should reach the UI: %d %s", code, body)
	}
	for _, q := range []string{"loc=/etc&name=20260101-020000", "loc=internal&name=../x", "loc=internal&name=--yes"} {
		if code, _ := o.GetJSON("/api/restore/plan?" + q); code != 400 {
			t.Errorf("%s should give 400, got %d", q, code)
		}
	}
}

func TestRestoreRunValidatesInputAndNeedsStepUp(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeRestore)
	const ref = `"loc":"internal","name":"20260101-020000"`
	for _, bad := range []string{
		`{` + ref + `}`,
		`{` + ref + `,"sites":["../x"]}`,
		`{` + ref + `,"sites":["a,b"]}`,
		`{` + ref + `,"sites":["--yes"]}`,
		`{` + ref + `,"dbs":["mariadb:mysql;drop"]}`,
		`{` + ref + `,"dbs":["oracle:x"]}`,
		`{` + ref + `,"tasks":["com.apple.x"]}`,
		`{` + ref + `,"dbs":["mariadb:toko"],"pairs":{"mariadb:toko":"../x"}}`,
		`{` + ref + `,"sites":["toko"],"key":"bukan kunci"}`,
		`{"loc":"/tmp","name":"20260101-020000","sites":["toko"]}`,
	} {
		if code, body := o.Post("/api/restore/run", bad); code != 400 || strings.Contains(body, "bukan kunci") {
			t.Errorf("%s should give 400 without repeating its content: %d %s", bad, code, body)
		}
	}
	good := `{` + ref + `,"sites":["toko","folder:Alat Lama"],"dbs":["mariadb:toko"],"tasks":["com.lab.job.toko"],"pairs":{"mariadb:toko":"toko"},"build":false,"key":"# public key: age1x\n` + rsKey + `\n"}`
	for p, body := range map[string]string{"/api/restore/run": good, "/api/restore/check": `{` + ref + `,"key":"` + rsKey + `"}`} {
		if code, _ := o.Post(p, body); code != 403 {
			t.Errorf("%s without re-entering the password should give 403, got %d", p, code)
		}
	}
	if strings.Contains(o.Calls(), "[restore]") {
		t.Fatalf("lab must not be called: %q", o.Calls())
	}
}

func TestRestoreKeyTravelsOnlyThroughStdin(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeRestore)
	o.Stepup()
	body := `{"loc":"internal","name":"20260101-020000","sites":["toko"],"dbs":["mariadb:toko"],"tasks":["com.lab.job.toko"],"pairs":{"mariadb:toko":"toko"},"build":false,"key":"` + rsKey + `"}`
	code, out := o.Post("/api/restore/run", body)
	if code != 202 {
		t.Fatalf("run: %d %s", code, out)
	}
	j := o.WaitJob(testenv.JobID(t, out))
	if j.Status != "sebagian" {
		t.Errorf("code 3 = partial, got %q", j.Status)
	}
	want := "[restore][apply][20260101-020000][--loc][internal][--lang][id][--sites][toko][--dbs][mariadb:toko][--tasks][com.lab.job.toko][--pair][mariadb:toko=toko][--no-build][--key-stdin][--yes] STDIN=[" + rsKey + "]"
	if !strings.Contains(o.Calls(), want) {
		t.Errorf("wrong arguments: %q", o.Calls())
	}
	if strings.Contains(j.Output+j.Action, rsKey) {
		t.Error("the key ended up in the job output")
	}
	// Nor in the database files of the panel, including the WAL.
	time.Sleep(100 * time.Millisecond)
	files, _ := filepath.Glob(o.Dbp + "*")
	if len(files) == 0 {
		t.Fatal("database files not found")
	}
	for _, f := range files {
		if b, _ := os.ReadFile(f); strings.Contains(string(b), rsKey) {
			t.Errorf("the key is stored in %s", filepath.Base(f))
		}
	}
}

func TestRestoreWritesAreClosedToTokens(t *testing.T) {
	if core.TokenAllowed("POST", "/api/restore/run") || core.TokenAllowed("POST", "/api/restore/check") || !core.TokenAllowed("GET", "/api/restore/backups") {
		t.Fatal("an API token must not restore, only read")
	}
}

func TestTaskEnableNeedsStepUp(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$1 $2" in "worker list") printf 'NAMA STATUS PID EXIT JADWAL/CMD\ntoko                    nonaktif      -       -     KeepAlive\tphp artisan queue:work\n';; *) echo ok;; esac`)
	if code, body := o.GetJSON("/api/tasks/worker"); code != 200 || !strings.Contains(body, `"status":"nonaktif"`) || !strings.Contains(body, "queue:work") {
		t.Fatalf("list: %d %s", code, body)
	}
	if code, _ := o.Post("/api/tasks/worker/toko/enable", `{}`); code != 403 {
		t.Fatalf("should give 403 without re-entering the password, got %d", code)
	}
	o.Stepup()
	if code, body := o.Post("/api/tasks/worker/toko/enable", `{}`); code != 200 || !strings.Contains(o.Calls(), "[worker][enable][toko]") {
		t.Fatalf("enable: %d %s", code, body)
	}
}
