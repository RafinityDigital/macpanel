package main

import (
	"encoding/json"
	"os"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/apispec"
	"github.com/RafinityDigital/macpanel/internal/server"
)

// The inputs in docs/openapi.json are read from the handlers. A handler written in another way must show up here, not silently end up without inputs.
func TestInputsAreReadFromTheHandlers(t *testing.T) {
	t.Chdir("../..")
	ops, err := apispec.Ops(server.Routes())
	if err != nil {
		t.Fatal(err)
	}
	fillInputs(ops, server.Routes())
	noBody := map[string]bool{ // handlers that really read no JSON body
		"/api/accounts/{name}/2fa-off": true, "/api/accounts/{name}/disable": true, "/api/accounts/{name}/enable": true, "/api/alerts/history/clear": true,
		"/api/auth/logout": true, "/api/db/{engine}/{name}/dump": true, "/api/db/{engine}/{name}/upload": true, "/api/egress/{id}/{action}": true,
		"/api/me/2fa/setup": true, "/api/notify/test": true, "/api/notify/telegram/test": true, "/api/notify/telegram/chats": true, "/api/notify/weekly/send": true,
	}
	by := map[string]string{}
	for _, o := range ops {
		b, _ := json.Marshal(o.Body)
		by[o.Method+" "+o.Path] = string(b) + "?" + strings.Join(o.Query, "&")
		if o.Method == "POST" && (o.Body == nil) != noBody[o.Path] {
			t.Errorf("%s: inputs found = %v; fix inputs.go or the noBody list", o.Path, o.Body != nil)
		}
	}
	for op, want := range map[string][]string{
		"POST /api/sites":                {`"name":{"type":"string"}`, `"apache":{"type":"boolean"}`, `"additionalProperties":false`},
		"POST /api/me/tokens":            {`"days":{"type":"integer"}`, `"scope":{"type":"string"}`},
		"POST /api/restore/run":          {`"loc":{"type":"string"}`, `"sites":{"items":{"type":"string"},"type":"array"}`}, // an embedded struct and a list
		"POST /api/warp/connect":         {`"properties":{}`},                                                               // read by a same-package callee
		"GET /api/jobs":                  {"?cursor&limit&q"},
		"GET /api/backups/prune-preview": {"?days&keep"},
	} {
		for _, w := range want {
			if !strings.Contains(by[op], w) {
				t.Errorf("%s: %s does not contain %s", op, by[op], w)
			}
		}
	}
	if _, err := os.Stat("docs/openapi.json"); err != nil {
		t.Fatal(err)
	}
}
