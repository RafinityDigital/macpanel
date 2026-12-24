package main

import (
	"encoding/json"
	"os"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/apispec"
	"github.com/RafinityDigital/macpanel/internal/server"
)

// Isian di docs/openapi.json dibaca dari handler. Handler yang ditulis dengan cara lain harus terlihat di sini, bukan diam-diam tanpa isian.
func TestInputsAreReadFromTheHandlers(t *testing.T) {
	t.Chdir("../..")
	ops, err := apispec.Ops(server.Routes())
	if err != nil {
		t.Fatal(err)
	}
	fillInputs(ops, server.Routes())
	noBody := map[string]bool{ // handler yang memang tidak membaca badan JSON
		"/api/accounts/{name}/2fa-off": true, "/api/accounts/{name}/disable": true, "/api/accounts/{name}/enable": true, "/api/alerts/history/clear": true,
		"/api/auth/logout": true, "/api/db/{engine}/{name}/dump": true, "/api/db/{engine}/{name}/upload": true, "/api/egress/{id}/{action}": true,
		"/api/me/2fa/setup": true, "/api/notify/test": true,
	}
	by := map[string]string{}
	for _, o := range ops {
		b, _ := json.Marshal(o.Body)
		by[o.Method+" "+o.Path] = string(b) + "?" + strings.Join(o.Query, "&")
		if o.Method == "POST" && (o.Body == nil) != noBody[o.Path] {
			t.Errorf("%s: isian terbaca = %v; perbaiki inputs.go atau daftar noBody", o.Path, o.Body != nil)
		}
	}
	for op, want := range map[string][]string{
		"POST /api/sites":                {`"name":{"type":"string"}`, `"apache":{"type":"boolean"}`, `"additionalProperties":false`},
		"POST /api/me/tokens":            {`"days":{"type":"integer"}`, `"scope":{"type":"string"}`},
		"POST /api/restore/run":          {`"loc":{"type":"string"}`, `"sites":{"items":{"type":"string"},"type":"array"}`}, // struct tertanam dan daftar
		"POST /api/warp/connect":         {`"properties":{}`},                                                               // dibaca fungsi sepaket yang dipanggil handler
		"GET /api/jobs":                  {"?cursor&limit&q"},
		"GET /api/backups/prune-preview": {"?days&keep"},
	} {
		for _, w := range want {
			if !strings.Contains(by[op], w) {
				t.Errorf("%s: %s tidak memuat %s", op, by[op], w)
			}
		}
	}
	if _, err := os.Stat("docs/openapi.json"); err != nil {
		t.Fatal(err)
	}
}
