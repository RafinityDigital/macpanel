package updates

import "testing"

func TestDockerTargets(t *testing.T) {
	for target, ok := range map[string]bool{"docker:scopeweaver": true, "docker:uptime-kuma": true, "docker:": false, "docker:../x": false, "docker:A": false, "docker:a b": false, "docker:-x": false} {
		if got := validTarget(target) == ""; got != ok {
			t.Errorf("%q: %v", target, got)
		}
	}
	c, err := ParseCheck(`{"items":[{"kind":"app","source":"docker","name":"scopeweaver","from":"v0.9.6","to":"v0.10.0","major":true,"upgradable":true,"target":"docker:scopeweaver","note":"major","auto":true,"auto_reason":"docker"}]}`)
	if err != nil || len(c.Items) != 1 || c.Items[0].Auto || c.Items[0].AutoReason != "docker" || !majorAllowed(c.Items[0].Target) {
		t.Fatalf("%+v %v", c.Items, err)
	}
}
