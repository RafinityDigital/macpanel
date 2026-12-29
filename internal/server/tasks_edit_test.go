package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const fakeTasks = `case "$1 $2" in
"worker show"|"job show") [ "$3" = "gone" ] && { echo "macpanel: worker 'gone' tidak ada" >&2; exit 1; }
printf '%s' '{"name":"queue","members":[{"name":"queue-1","on":true}],"type":"shell","dir":"/x","cmd":"","script":"export DB_PASSWORD=rahasia123\\nphp artisan token:clean --token=abc","url":"","php":"8.4","env":["PORT"],"procs":1}';;
*) echo "OK: fine"; cat >/dev/null;;
esac`

// The form saves back what it shows. A masked password would replace the real one, so nothing may be masked here; the price is the password prompt.
func TestTheEditFormGetsTheRealScript(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeTasks)
	if code, body := o.GetJSON("/api/tasks/worker/queue-1"); code != 403 || strings.Contains(body, "rahasia123") {
		t.Fatalf("without the password: %d %s", code, body)
	}
	o.Stepup()
	code, body := o.GetJSON("/api/tasks/worker/queue-1")
	if code != 200 || !strings.Contains(body, "DB_PASSWORD=rahasia123") || !strings.Contains(body, "--token=abc") {
		t.Fatalf("%d %s", code, body)
	}
	if code, _ := o.GetJSON("/api/tasks/worker/gone"); code != 404 {
		t.Errorf("a task that is gone: %d", code)
	}
	for _, scope := range []string{"read", "operate"} {
		tok, _ := o.MkToken(scope)
		if code, body := o.Bearer("GET", "/api/tasks/worker/queue-1", "", tok); code != 403 || strings.Contains(body, "rahasia123") {
			t.Errorf("%s token: %d %s", scope, code, body)
		}
	}
	_, audit := o.GetJSON("/api/audit")
	if !strings.Contains(audit, "task_read") || strings.Contains(audit, "rahasia123") {
		t.Errorf("audit: %s", audit)
	}
}

func TestAnEditSendsOnlyWhatChanged(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeTasks)
	dir := o.App.Wwwroot + "/proj"
	if code, _ := o.Post("/api/tasks/worker/queue-1/edit", `{"procs":2}`); code != 403 {
		t.Fatalf("without the password: %d", code)
	}
	o.Stepup()
	for _, c := range [][3]string{ // kind, body, arguments of lab
		{"worker", `{"procs":2}`, "[worker][edit][x][--procs][2]"},
		{"worker", `{"procs":1}`, "[worker][edit][x][--procs][1]"},
		{"worker", `{"php":"auto"}`, "[worker][edit][x][--php][auto]"},
		{"worker", `{"type":"php","cmd":"php artisan horizon"}`, "[worker][edit][x][--type][php][--cmd][php artisan horizon]"},
		{"worker", `{"name":"x","dir":"` + dir + `"}`, "[worker][edit][x][--dir][" + dir + "]"},
		{"worker", `{"type":"node"}`, "[worker][edit][x][--type][node]"},
		{"job", `{"at":"04:30"}`, "[job][edit][x][--at][04:30]"},
		{"job", `{"type":"shell","script":"echo hai"}`, "[job][edit][x][--type][shell][--script-stdin]"},
	} {
		code, body := o.Post("/api/tasks/"+c[0]+"/x/edit", c[1])
		calls := strings.Split(strings.TrimSpace(o.Calls()), "\n")
		if last := calls[len(calls)-1]; code != 200 || !strings.HasPrefix(strings.TrimSpace(last), "CALL:"+c[2]+" STDIN=") {
			t.Errorf("%s: %d %s\n%s", c[1], code, body, last)
		}
	}
	for _, c := range [][2]string{
		{"worker", `{}`}, {"worker", `{"name":"other","procs":2}`}, {"worker", `{"cmd":"php artisan horizon"}`}, {"worker", `{"type":"php","cmd":"php -r x"}`},
		{"worker", `{"type":"php","cmd":"node x.js"}`}, {"worker", `{"every":"5m"}`}, {"worker", `{"procs":9}`}, {"worker", `{"dir":"/etc"}`}, {"worker", `{"php":"7.4"}`},
		{"job", `{"procs":2}`}, {"job", `{"at":"04:30","every":"5m"}`}, {"job", `{"type":"shell","script":"x","url":"https://a.test"}`}, {"job", `{"type":"url","url":"ftp://a"}`},
	} {
		before := o.Calls()
		if code, body := o.Post("/api/tasks/"+c[0]+"/x/edit", c[1]); code != 400 || o.Calls() != before {
			t.Errorf("%s %s must be refused before lab runs: %d %s", c[0], c[1], code, body)
		}
	}
}

func TestPauseIsAStopSoItAsksForThePassword(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeTasks)
	if code, _ := o.Post("/api/tasks/job/night/disable", `{}`); code != 403 {
		t.Fatalf("%d", code)
	}
	o.Stepup()
	if code, _ := o.Post("/api/tasks/job/night/disable", `{}`); code != 200 || !strings.Contains(o.Calls(), "CALL:[job][disable][night]") {
		t.Errorf("%d %s", code, o.Calls())
	}
}
