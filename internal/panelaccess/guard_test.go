package panelaccess

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
)

func TestTheListEndsWithTheGuardAndReadsBackWithoutIt(t *testing.T) {
	a := &core.App{NginxDir: "/srv/nginx"}
	got := Render(nil, nil, guardLines(a))
	if !strings.HasSuffix(got, "deny all;\n"+guardLines(a)) || strings.Contains(Render(nil, nil, ""), "guard") {
		t.Fatal(got)
	}
}
