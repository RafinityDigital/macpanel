package server_test

import (
	"os"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/warp"
)

// The root service of the Mac that runs the tests writes whether the proxy for all apps works, and that becomes an alert. No test may depend on it.
func TestMain(m *testing.M) {
	warp.TunStatusFile = "/nonexistent/status.json"
	os.Exit(m.Run())
}
