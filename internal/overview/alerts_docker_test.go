package overview

import (
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/services"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/system"
)

func dockerSite(http int, mode, target string, enabled bool) []sites.SiteRow {
	return []sites.SiteRow{{SiteInfo: sites.SiteInfo{Name: "sw", Host: "sw.lab", Mode: mode, Target: target}, Enabled: enabled, HTTP: http}}
}

func dockerSvc(state string, installed bool) []services.ServiceInfo {
	return []services.ServiceInfo{{ID: "docker", Label: "Docker", Installed: installed, Optional: true, State: state}}
}

func siteAlert(as []Alert) *Alert {
	for i := range as {
		if as[i].ID == "site-sw" {
			return &as[i]
		}
	}
	return nil
}

var okSys = &system.SystemInfo{DiskTotal: 100, DiskFree: 90, Mem: 10, Backup: &system.BackupInfo{At: time.Now().Unix()}}

func TestSiteOnStoppedDockerIsWarnNotCritical(t *testing.T) {
	owners := WithDockerDeps(map[string]string{"8787": "scopeweaver"})
	for _, code := range []int{502, 503, 0} {
		a := siteAlert(ComputeAlerts(okSys, dockerSvc("stopped", true), dockerSite(code, "proxy", "8787", true), time.Now(), true, owners))
		if a == nil || a.Level != "warn" || a.Code != "site.docker" || a.Link != "#/docker" || a.Args["project"] != "scopeweaver" || a.Args["host"] != "sw.lab" {
			t.Fatalf("http %d: %+v", code, a)
		}
	}
}

func TestDockerAwareAlertDoesNotHideRealProblems(t *testing.T) {
	owners := WithDockerDeps(map[string]string{"8787": "scopeweaver"})
	now := time.Now()
	cases := []struct {
		name string
		svc  []services.ServiceInfo
		rows []sites.SiteRow
		opts []AlertOpt
		want string
	}{
		{"docker jalan tetapi situs 502 tetap kritis", dockerSvc("running", true), dockerSite(502, "proxy", "8787", true), []AlertOpt{owners}, "site.error"},
		{"situs bukan milik compose tetap kritis saat docker mati", dockerSvc("stopped", true), dockerSite(502, "proxy", "9999", true), []AlertOpt{owners}, "site.error"},
		{"tanpa opsi perilaku lama tetap", dockerSvc("stopped", true), dockerSite(502, "proxy", "8787", true), nil, "site.error"},
		{"mode php dengan target sama bukan situs docker", dockerSvc("stopped", true), dockerSite(502, "php", "8787", true), []AlertOpt{owners}, "site.error"},
		{"docker tidak terpasang", dockerSvc("stopped", false), dockerSite(502, "proxy", "8787", true), []AlertOpt{owners}, "site.error"},
		{"tidak menjawab tanpa docker mati tetap kritis", dockerSvc("running", true), dockerSite(0, "proxy", "8787", true), []AlertOpt{owners}, "site.down"},
	}
	for _, c := range cases {
		a := siteAlert(ComputeAlerts(okSys, c.svc, c.rows, now, true, c.opts...))
		if a == nil || a.Level != "bad" || a.Code != c.want {
			t.Errorf("%s: %+v", c.name, a)
		}
	}
	if siteAlert(ComputeAlerts(okSys, dockerSvc("stopped", true), dockerSite(502, "proxy", "8787", false), now, true, owners)) != nil {
		t.Error("situs yang dijeda tidak boleh memunculkan peringatan")
	}
	if siteAlert(ComputeAlerts(okSys, dockerSvc("stopped", true), dockerSite(200, "proxy", "8787", true), now, true, owners)) != nil {
		t.Error("situs yang sehat tidak boleh memunculkan peringatan")
	}
	if siteAlert(ComputeAlerts(okSys, dockerSvc("stopped", true), dockerSite(0, "proxy", "8787", true), now, false, owners)) != nil {
		t.Error("tanpa pemeriksaan (probed=false) HTTP 0 bukan kegagalan")
	}
}
