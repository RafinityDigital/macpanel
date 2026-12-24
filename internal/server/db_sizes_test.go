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
		t.Fatalf("bukan JSON: %v %s", err, body)
	}
	if r.Sizes["mysql"]["untung_demo"] != 2048 || r.Sizes["pgsql"]["dev"] != 7000000 || r.Sizes["pgsql"]["proj"] != 123 {
		t.Fatalf("ukuran sah harus lewat: %s", body)
	}
	if _, bad := r.Sizes["mysql"]["Bad Name"]; bad || strings.Contains(body, "Bad Name") {
		t.Fatalf("nama tak sah tidak boleh diteruskan ke UI: %s", body)
	}
	if _, neg := r.Sizes["mysql"]["neg"]; neg {
		t.Fatalf("ukuran negatif harus dibuang: %s", body)
	}
	if _, extra := r.Sizes["zzz"]; extra || strings.Contains(body, "zzz") {
		t.Fatalf("mesin tak dikenal harus dibuang: %s", body)
	}
	if r.Sizes["mariadb"] == nil || !strings.Contains(body, `"mariadb":{}`) {
		t.Fatalf("mesin kosong harus {} (bukan null): %s", body)
	}
}

func TestDBSizesNeedsLogin(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	if code, _ := o.As("", "", "GET", "/api/db/sizes", ""); code != 401 {
		t.Fatalf("tanpa login harus 401, dapat %d", code)
	}
}
