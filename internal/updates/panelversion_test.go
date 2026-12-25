package updates_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// "MacPanel is up to date" may only be said when the versions were really compared, so the answer names the version that was.
func TestTheCheckNamesTheComparedPanelVersion(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	for _, c := range []struct{ lab, want string }{
		{`"panel":"v0.2.0-3-g1ef14f4-dirty",`, `"panel":"v0.2.0-3-g1ef14f4-dirty"`},
		{`"panel":"",`, `"panel":""`},
		{``, `"panel":""`}, // an older lab
		{`"panel":"<b>v1</b>",`, `"panel":""`},
	} {
		o.SetLab("printf '%s' '{" + c.lab + `"items":[],"pins":[],"errors":[]}` + "'\n")
		if _, b := o.GetJSON("/api/updates?fresh=1"); !strings.Contains(b, c.want) {
			t.Errorf("lab sends %q: %s does not contain %s", c.lab, b, c.want)
		}
	}
}
