package sites_test

import (
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// The handlers look at the config first, but what is written goes through applyConf, so a handler that forgets to look must not be a way around it.
func TestAnOperatorIsHeldToTheFolderWhereTheConfigIsWritten(t *testing.T) {
	o := testenv.NewSiteEnv(t)
	o.SetFile("Developer/lain/public/index.php", "<?php")
	seen := o.SiteConf("demo")
	moved := strings.ReplaceAll(seen, "/proj/public", "/lain/public")
	if moved == seen {
		t.Fatal("the site does not serve proj/public any more, so this test moves nothing")
	}
	before, calls := len(o.App.Store.Versions("demo")), o.Calls()

	w := httptest.NewRecorder()
	operator := &store.Session{User: "budi", Role: store.RoleOperator, Access: store.Access{Sites: []string{"demo"}}}
	if _, ok := sites.ApplyConf(o.App, w, operator, "demo", seen, moved, "uji"); ok || w.Code != 403 || !strings.Contains(w.Body.String(), "err.sites.operator_place") {
		t.Errorf("an operator moved the site: %v %d %s", ok, w.Code, w.Body)
	}
	if o.SiteConf("demo") != seen || len(o.App.Store.Versions("demo")) != before || o.Calls() != calls {
		t.Error("something was changed")
	}

	w = httptest.NewRecorder()
	if _, ok := sites.ApplyConf(o.App, w, &store.Session{User: "admin", Role: store.RoleAdmin}, "demo", seen, moved, "uji"); !ok || o.SiteConf("demo") != moved {
		t.Errorf("an admin may move it: %v %d %s", ok, w.Code, w.Body)
	}
}
