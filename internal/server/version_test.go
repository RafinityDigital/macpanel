package server_test

import (
	"encoding/json"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/server"
	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/version"
)

func setVersion(t *testing.T, v, commit string) {
	t.Helper()
	was, wasCommit := version.Version, version.Commit
	version.Version, version.Commit = v, commit
	t.Cleanup(func() { version.Version, version.Commit = was, wasCommit })
}

// A version number helps to find a matching vulnerability, so only signed-in users and commands on the Mac itself get it.
func TestVisitorsWhoHaveNotSignedInNeverSeeTheVersion(t *testing.T) {
	setVersion(t, "v9.8.7-3-gabcdef0", "abcdef0")
	o := testenv.NewOpsEnv(t, "")
	pwd := testenv.CookieOf(o.Do("POST", "/api/auth/login", testenv.LoginBody, "", "", nil)) // right password, 2FA code still to come
	if pwd == "" {
		t.Fatal("setup: no session in the password stage")
	}
	for _, path := range []string{"/healthz", "/api/settings/public"} {
		for who, cookie := range map[string]string{"no session": "", "forged session": "forgedtoken", "password stage": pwd} {
			w := o.Do("GET", path, "", cookie, "", nil)
			if w.Code != 200 || strings.Contains(w.Body.String(), "9.8.7") || strings.Contains(w.Body.String(), "abcdef0") {
				t.Errorf("%s, %s: %d %s", path, who, w.Code, w.Body)
			}
		}
	}
	for _, path := range []string{"/api/settings", "/api/settings/public"} {
		_, b := o.GetJSON(path)
		var got struct {
			Name, Version, Commit string
			Built                 int64
		}
		if json.Unmarshal([]byte(b), &got) != nil || got.Name == "" || got.Version != "v9.8.7-3-gabcdef0" || got.Commit != "abcdef0" || got.Built < 1_700_000_000 {
			t.Errorf("%s when signed in: %s", path, b)
		}
	}
}

func TestHealthTellsTheVersionOnlyToTheMacItself(t *testing.T) {
	setVersion(t, "v9.8.7", "abcdef0")
	e := testenv.NewEnv(t)
	ask := func(host, remote string, hdr map[string]string) string {
		r := httptest.NewRequest("GET", "/healthz", nil)
		r.Host, r.RemoteAddr = host, remote
		for k, v := range hdr {
			r.Header.Set(k, v)
		}
		w := httptest.NewRecorder()
		server.Handler(e.App).ServeHTTP(w, r)
		var m map[string]string
		if err := json.Unmarshal(w.Body.Bytes(), &m); w.Code != 200 || err != nil || m["status"] != "ok" {
			t.Fatalf("healthz: %d %s", w.Code, w.Body)
		}
		delete(m, "status")
		b, _ := json.Marshal(m)
		return string(b)
	}
	const local = "127.0.0.1:50000"
	for _, host := range []string{"127.0.0.1:9100", "[::1]:9100"} {
		if got := ask(host, local, nil); got != `{"version":"v9.8.7"}` {
			t.Errorf("from the Mac itself through %s: %s", host, got)
		}
	}
	for name, got := range map[string]string{
		"through nginx":                    ask("panel.lab", local, map[string]string{"X-Real-IP": "100.64.0.20", "X-Forwarded-For": "100.64.0.20"}),
		"through nginx, forged Host":       ask("127.0.0.1:9100", local, map[string]string{"X-Forwarded-For": "100.64.0.20"}),
		"proxy without forwarding headers": ask("panel.example.com", local, nil),
		"not loopback":                     ask("127.0.0.1:9100", "100.64.0.20:50000", nil),
	} {
		if got != `{}` {
			t.Errorf("%s: %s", name, got)
		}
	}
}
