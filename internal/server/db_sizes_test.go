package server_test

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestDBSizesReturnsOnlyValidNamesAndKnownEngines(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	code, body := o.As(o.Cookie, o.Csrf, "GET", "/api/db/sizes", "")
	if code != 200 {
		t.Fatalf("GET /api/db/sizes: %d %s", code, body)
	}
	var r struct {
		Sizes map[string]map[string]int64 `json:"sizes"`
	}
	if err := json.Unmarshal([]byte(body), &r); err != nil {
		t.Fatalf("not JSON: %v %s", err, body)
	}
	if r.Sizes["mysql"]["untung_demo"] != 2048 || r.Sizes["pgsql"]["dev"] != 7000000 || r.Sizes["pgsql"]["proj"] != 123 {
		t.Fatalf("a valid size should pass: %s", body)
	}
	if _, bad := r.Sizes["mysql"]["Bad Name"]; bad || strings.Contains(body, "Bad Name") {
		t.Fatalf("an invalid name must not be passed on to the UI: %s", body)
	}
	if _, neg := r.Sizes["mysql"]["neg"]; neg {
		t.Fatalf("a negative size should be dropped: %s", body)
	}
	if _, extra := r.Sizes["zzz"]; extra || strings.Contains(body, "zzz") {
		t.Fatalf("an unknown engine should be dropped: %s", body)
	}
	if r.Sizes["mariadb"] == nil || !strings.Contains(body, `"mariadb":{}`) {
		t.Fatalf("an empty engine should be {} (not null): %s", body)
	}
}

func TestDBSizesNeedsLogin(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if code, _ := o.As("", "", "GET", "/api/db/sizes", ""); code != 401 {
		t.Fatalf("should give 401 without login, got %d", code)
	}
}
