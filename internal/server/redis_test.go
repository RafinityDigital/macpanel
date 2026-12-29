package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// The real cause (password does not match, Redis still loading data, not installed) must reach the user. All of them used to become "Redis is not responding"
// or "the key does not exist", although each needs a different action.
func TestRedisErrorsKeepTheirCause(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	lab := o.SetLab
	ask := map[string]func() (int, string){
		"info": func() (int, string) { return o.GetJSON("/api/redis/info?db=0") },
		"scan": func() (int, string) { return o.GetJSON("/api/redis/scan?db=0&pattern=*") },
		"get":  func() (int, string) { return o.Post("/api/redis/get", `{"db":"0","key":"a"}`) },
	}
	for name, do := range ask {
		lab(`echo "macpanel: Redis meminta kata sandi tetapi redis.env salah" >&2; exit 1`)
		if code, b := do(); code != 422 || !strings.Contains(b, "Redis meminta kata sandi") {
			t.Errorf("%s: the cause is lost: %d %s", name, code, b)
		}
		// a traceback is not a message for the user
		lab(`printf 'Traceback (most recent call last):\n  File "x"\nValueError: y\n' >&2; exit 1`)
		if code, b := do(); code != 502 || strings.Contains(b, "Traceback") {
			t.Errorf("%s: the traceback leaked: %d %s", name, code, b)
		}
		lab(`echo '{"ok":1}'`)
		if code, _ := do(); code != 200 {
			t.Errorf("%s: normal response: %d", name, code)
		}
	}
}
