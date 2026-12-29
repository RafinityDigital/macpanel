package server_test

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/databases"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// What a worker, a cron job or a container prints can hold visitor data, so it is as closed as the log of an app: admins, and tokens with scope full.
func TestWorkerAndContainerLogsAreForAdmins(t *testing.T) {
	o := testenv.NewOpsEnv(t, `echo 'isi-log-worker'`)
	o.Stepup()
	routes := map[string]string{
		"/api/tasks/worker/kerja/logs": "/api/tasks/{kind}/{name}/logs", "/api/tasks/job/kerja/logs": "/api/tasks/{kind}/{name}/logs",
		"/api/docker/containers/toko-app/logs": "/api/docker/containers/{id}/logs", "/api/docker/compose/proj/logs": "/api/docker/compose/{project}/logs",
	}
	for _, scope := range []string{"read", "operate", "full"} {
		tok, _ := o.MkToken(scope)
		for url, pattern := range routes {
			code, body := o.Bearer("GET", url, "", tok)
			if open := scope == "full"; open != (code == 200) || open != strings.Contains(body, "isi-log-worker") || !open && code != 403 {
				t.Errorf("%s token, %s: %d %s", scope, url, code, body)
			}
			if least, _ := core.TokenScope("GET", pattern); least != "full" {
				t.Errorf("the route list says %q for %s", least, pattern)
			}
		}
	}
	for _, c := range []struct {
		ss   *store.Session
		open bool
	}{
		{nil, false}, {&store.Session{Role: "viewer"}, false}, {&store.Session{Role: "admin"}, true},
		{&store.Session{Role: "admin", Via: "token", Scope: "read"}, false}, {&store.Session{Role: "viewer", Via: "token", Scope: "full"}, false},
	} {
		if (core.AppLogRefusal(c.ss) == "") != c.open {
			t.Errorf("%+v", c)
		}
	}
	if code, body := o.GetJSON("/api/services/nginx/logs"); code != 200 {
		t.Errorf("the log of a service stays open: %d %s", code, body)
	}
}

// A slow query log holds whole queries, with the values of customers in them.
func TestTheSlowQueryLogIsForAdmins(t *testing.T) {
	o := testenv.NewCfgEnv(t)
	o.Stepup()
	const url, pattern = "/api/dbcfg/mysql/slow", "/api/dbcfg/{engine}/slow"
	for _, scope := range []string{"read", "operate", "full"} {
		tok, _ := o.MkToken(scope)
		code, body := o.Bearer("GET", url, "", tok)
		if open := scope == "full"; open != (code == 200) || open != strings.Contains(body, "slow log") || !open && code != 403 {
			t.Errorf("%s token: %d %s", scope, code, body)
		}
	}
	if least, _ := core.TokenScope("GET", pattern); least != "full" {
		t.Errorf("the route list says %q", least)
	}
	if code, body := o.GetJSON(url); code != 200 {
		t.Errorf("an admin in the browser: %d %s", code, body)
	}
	viewer := &store.Session{Role: store.RoleViewer}
	w := httptest.NewRecorder()
	r := httptest.NewRequest(http.MethodGet, url, nil)
	r.SetPathValue("engine", "mysql")
	databases.SlowLog(o.App, w, r, viewer)
	if w.Code != 403 || strings.Contains(w.Body.String(), "slow log") {
		t.Errorf("a read-only account: %d %s", w.Code, w.Body)
	}
}
