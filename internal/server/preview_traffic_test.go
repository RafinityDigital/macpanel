package server_test

import (
	"encoding/json"
	"fmt"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/traffic"
)

// Trying something out is not a visit: Analytics of all sites leaves the copies out, and the page of a copy still has its own numbers.
func TestAnalyticsOfAllSitesLeavesTestCopiesOut(t *testing.T) {
	o := testenv.NewPreviewEnv(t)
	now, log := o.App.Now(), ""
	for _, host := range []string{"demo.lab", loginCopy + ".lab", loginCopy + ".lab"} {
		log += visit{now, host, "198.51.100.1", "/", chromeLinux, "", "", "", "", 200, 1}.String()
	}
	write(t, traffic.LogFile(o.App), []byte(log))
	for path, want := range map[string]string{"/api/traffic?days=1": "1 1 1", "/api/sites/" + loginCopy + "/traffic?days=1": "2 0 2", "/api/sites/demo/traffic?days=1": "1 0 1"} {
		var d analytics
		code, b := o.GetJSON(path)
		if code != 200 || json.Unmarshal([]byte(b), &d) != nil {
			t.Fatalf("%s: %d %s", path, code, b)
		}
		if got := fmt.Sprint(d.Requests, len(d.Sites), len(d.Recent)); got != want {
			t.Errorf("%s: %s, want %s", path, got, want)
		}
	}
}
