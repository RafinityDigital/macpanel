package tasks_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestTaskRuns(t *testing.T) {
	o := testenv.NewOpsEnv(t, `printf '%s' '{"tasks":[{"name":"malam","recording":true,"now":100,"day":{"runs":1,"failed":1,"median":null,"longest":null},"runs":[{"start":1,"end":3,"code":7,"state":"failed","output":"password=hunter2 boom"}]},{"name":"b","runs":null}]}'`)
	code, body := o.GetJSON("/api/tasks/job/malam/runs")
	if code != 200 || !strings.Contains(body, `"code":7`) || !strings.Contains(body, "boom") || !strings.Contains(o.Calls(), "[job][runs][malam][--json]") {
		t.Fatalf("%d %s", code, body)
	}
	if strings.Contains(body, "hunter2") || strings.Contains(body, `"runs":null`) {
		t.Errorf("%s", body)
	}
	o.Stepup()
	for scope, want := range map[string]int{"read": 403, "operate": 403, "full": 200} {
		tok, _ := o.MkToken(scope)
		if c, b := o.Bearer("GET", "/api/tasks/job/malam/runs", "", tok); c != want {
			t.Errorf("%s: %d %s", scope, c, b)
		}
	}
	for path, want := range map[string]int{"/api/tasks/lain/malam/runs": 400, "/api/tasks/job/-x/runs": 400} {
		if c, b := o.GetJSON(path); c != want {
			t.Errorf("%s: %d %s", path, c, b)
		}
	}
	o.SetLab("echo 'lab: tidak ada' >&2; exit 1\n")
	if c, b := o.GetJSON("/api/tasks/job/malam/runs"); c != 404 {
		t.Errorf("%d %s", c, b)
	}
}
