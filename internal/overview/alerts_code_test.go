package overview

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/services"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/system"
)

// Every core alert carries Code + Args so that the UI can translate it; the Indonesian text stays as the fallback.
func TestCoreAlertsCarryTranslationCodes(t *testing.T) {
	days := 3
	got := ComputeAlerts(
		&system.SystemInfo{DiskTotal: 100, DiskFree: 5, Mem: 97},
		[]services.ServiceInfo{{ID: "redis", Label: "Redis", Installed: true, State: "stopped"}},
		[]sites.SiteRow{{SiteInfo: sites.SiteInfo{Name: "shop", Host: "shop.lab"}, Enabled: true, HTTP: 0, SSLDays: &days}},
		time.Now(), true)
	want := map[string]bool{"disk.bad": false, "mem.high": false, "svc.down": false, "site.down": false, "ssl.soon": false, "backup.none": false}
	for _, a := range got {
		if a.Title == "" || a.Detail == "" {
			t.Errorf("the fallback text is missing: %+v", a)
		}
		if _, ok := want[a.Code]; ok {
			want[a.Code] = true
		} else {
			t.Errorf("unknown or empty code: %q (%s)", a.Code, a.ID)
		}
	}
	for c, seen := range want {
		if !seen {
			t.Errorf("the alert %s did not appear", c)
		}
	}
	for _, a := range got {
		if a.Code == "site.down" && a.Args["host"] != "shop.lab" {
			t.Errorf("wrong args host: %v", a.Args)
		}
		if a.Code == "ssl.soon" && a.Args["n"] != 3 {
			t.Errorf("wrong args n: %v", a.Args)
		}
	}
}
