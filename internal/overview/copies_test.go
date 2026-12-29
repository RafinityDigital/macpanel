package overview_test

import (
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/menubar"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// A copy that needs somebody reaches the bell; that it does not answer is nobody's problem.
func TestAlertsAboutTestCopies(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	o.SetNow(time.Unix(1800000000, 0))
	alerts := func() map[string]overview.Alert {
		o.Advance(overview.AlertsTTL + time.Second)
		l, _ := overview.CurrentAlerts(o.App)
		out := map[string]overview.Alert{}
		for _, a := range l {
			if strings.HasPrefix(a.ID, "preview") || strings.Contains(a.ID+a.Title, "demo-") {
				out[a.ID] = a
			}
		}
		return out
	}
	got := alerts()
	if a := got["preview-demo-fix-ongkir"]; len(got) != 1 || a.Level != "warn" || a.Code != "preview.failed" || a.Args["host"] != "demo-fix-ongkir.lab" || a.Link != "#/website/demo/cabang" {
		t.Fatalf("%+v", got)
	}
	if strings.Contains(o.Calls(), "[preview][list]") {
		t.Error("lab was asked although no copy can be old yet")
	}
	o.SetCopies(strings.Replace(testenv.PreviewRecord, `"state":"failed"`, `"state":"stuck"`, 1))
	if a := alerts()["preview-demo-fix-ongkir"]; a.Code != "preview.stuck" {
		t.Errorf("%+v", a)
	}

	// Two weeks later nobody opened one of them.
	ok := strings.Replace(testenv.PreviewRecord, `"state":"failed"`, `"state":"ok"`, 1)
	o.SetCopies(ok)
	o.SetPreview("list", strings.Replace(testenv.PreviewList, `"old":false`, `"old":true`, 1))
	o.Advance(15 * 24 * time.Hour)
	a := alerts()["previews-old"]
	if a.Code != "preview.old" || a.Args["names"] != "demo-feature-login-baru-12" || a.Link != "#/website/demo/cabang" {
		t.Fatalf("%+v", a)
	}
	before := strings.Count(o.Calls(), "[preview][list]")
	alerts()
	if n := strings.Count(o.Calls(), "[preview][list]"); n != before {
		t.Errorf("lab is asked every minute: %d after %d", n, before)
	}
	// What cannot be read is unknown, not solved.
	o.SetCopies("{rusak")
	if _, there := alerts()["previews-old"]; !there {
		t.Error("a damaged record made the alert disappear")
	}
	o.SetCopies("")
	if got := alerts(); len(got) != 0 {
		t.Errorf("no copies: %+v", got)
	}
}

func TestTheMenuBarLeavesTestCopiesOut(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	names := ""
	for _, s := range menubar.Read(o.App, "id").Sites {
		names += s.Name + " "
	}
	if !strings.Contains(names, "demo ") || strings.Contains(names, "demo-") {
		t.Error(names)
	}
}
