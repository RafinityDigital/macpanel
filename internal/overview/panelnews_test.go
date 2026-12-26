package overview

import "testing"

func TestANewPanelVersionIsANewAlertPerVersion(t *testing.T) {
	if got := panelNews(""); got != nil {
		t.Fatalf("nothing new: %+v", got)
	}
	a, b := panelNews("v2.0.0")[0], panelNews("v3.0.0")[0]
	if a.ID == b.ID {
		t.Error("whoever has read v2.0.0 must still hear about v3.0.0")
	}
	if a.Code != "panel.update" || a.Args["version"] != "v2.0.0" || a.Level != "warn" || !a.Local || a.Link != "#/pembaruan/macpanel" {
		t.Errorf("%+v", a)
	}
}
