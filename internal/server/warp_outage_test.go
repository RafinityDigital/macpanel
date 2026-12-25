package server_test

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/warp"
)

func writeWarpState(t *testing.T, home, body string) {
	t.Helper()
	d := filepath.Join(home, ".config", "macminiops")
	if err := os.MkdirAll(d, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(d, "warp-sysproxy.json"), []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
}

// fakeTun: the All apps coverage of this machine must not decide the result of a test.
func fakeTun(t *testing.T) {
	t.Helper()
	old := warp.TunStatusFile
	t.Cleanup(func() { warp.TunStatusFile = old })
	warp.TunStatusFile = filepath.Join(t.TempDir(), "status.json")
}

// While All apps coverage is on, every app goes where it sends them, so "apps go out without a proxy" is not true (2026-12-25: this alert stayed for hours).
func TestNoSystemProxyAlertWhileAllAppsAreCovered(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	fakeTun(t)
	now := o.App.Now()
	off := now.Add(-2 * time.Hour).Unix()
	guard := fmt.Sprintf(`{"services":{},"strict":false,"guard":{"auto_off":{"at":%d}},"last_off":{"off_at":%d}}`, off, off)
	held := fmt.Sprintf(`{"services":{},"strict":true,"held":{"at":%d}}`, off)
	for _, c := range []struct {
		name, warp, state string
		age               time.Duration
		want              bool
	}{
		{"on", guard, "on", 0, false},
		{"during a trial", guard, "trial", 0, false},
		{"holding has its own alert", guard, "held", 0, false},
		{"waiting has its own alert", guard, "waiting", 0, false},
		{"off", guard, "off", 0, true},
		{"failed", guard, "failed", 0, true},
		{"no report for a minute", guard, "on", time.Minute, true},
		{"strict mode still cuts off apps that follow the system proxy", held, "on", 0, true},
	} {
		writeWarpState(t, o.Home, c.warp)
		body := fmt.Sprintf(`{"state":%q,"since":%d,"beat":%d,"kept":true}`, c.state, off, now.Add(-c.age).Unix())
		if err := os.WriteFile(warp.TunStatusFile, []byte(body), 0o600); err != nil {
			t.Fatal(err)
		}
		if got := warp.OutageNow(o.App) != nil; got != c.want {
			t.Errorf("%s: outage=%v, should be %v", c.name, got, c.want)
		}
	}
}

// A system proxy that the guard turned off and that is not on again must show up as an alert in /api/alerts; once it is on again (on_at is set) or its record
// is damaged, there is no such alert.
func TestAlertsWarnWhileSystemProxyIsOffByGuard(t *testing.T) {
	fakeTun(t)
	cases := []struct {
		name, body string
		want       bool
	}{
		{"off", `{"services":{},"last_off":{"off_at":%d}}`, true},
		{"back on", `{"services":{},"last_off":{"off_at":%d,"on_at":%d}}`, false},
		{"no record", `{"services":{}}`, false},
		{"corrupt", `{"services":{},"last_off":{"off_at":"x"}}`, false},
		{"not JSON", `tidak`, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			o := testenv.NewOpsEnv(t, "")
			off := o.App.Now().Add(-2 * time.Hour).Unix()
			body := c.body
			if n := strings.Count(body, "%d"); n == 1 {
				body = fmt.Sprintf(body, off)
			} else if n == 2 {
				body = fmt.Sprintf(body, off, off+600)
			}
			writeWarpState(t, o.Home, body)
			code, out := o.GetJSON("/api/alerts")
			if code != 200 {
				t.Fatalf("alerts: %d %s", code, out)
			}
			got := strings.Contains(out, `"warp-sysproxy-off"`) && strings.Contains(out, `"code":"warp.autooff"`) && strings.Contains(out, `"#/sistem/proxy"`)
			if got != c.want {
				t.Fatalf("alert=%v, should be %v: %s", got, c.want, out)
			}
		})
	}
}

func TestOutageInTheFutureIsIgnored(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	writeWarpState(t, o.Home, fmt.Sprintf(`{"services":{},"last_off":{"off_at":%d}}`, o.App.Now().Add(time.Hour).Unix()))
	if warp.OutageNow(o.App) != nil {
		t.Fatal("a turn-off time in the future should be ignored")
	}
}

// Strict mode that is holding traffic is also an alert on every page, with a different sentence than "turned off by the guard".
func TestAlertsWarnWhileStrictModeHoldsTraffic(t *testing.T) {
	fakeTun(t)
	o := testenv.NewOpsEnv(t, "")
	writeWarpState(t, o.Home, fmt.Sprintf(`{"services":{},"strict":true,"held":{"at":%d}}`, o.App.Now().Add(-time.Hour).Unix()))
	if _, out := o.GetJSON("/api/alerts"); !strings.Contains(out, `"code":"warp.held"`) || strings.Contains(out, `"warp.autooff"`) {
		t.Fatal(out)
	}
	writeWarpState(t, o.Home, `{"services":{},"strict":true}`)
	if warp.OutageNow(o.App) != nil {
		t.Fatal("strict mode that holds nothing should not be an outage")
	}
}

// States of the All apps coverage that the user needs to know about appear on every page; normal states and a damaged file do not.
func TestAlertsForAllAppsCoverage(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	fakeTun(t)
	now := o.App.Now()
	for state, code := range map[string]string{"held": "tun.held", "waiting": "tun.waiting", "failed": "tun.failed", "on": "", "trial": "", "off": "", "<b>": ""} {
		if err := os.WriteFile(warp.TunStatusFile, []byte(fmt.Sprintf(`{"state":%q,"since":%d,"kept":true}`, state, now.Unix()-60)), 0o600); err != nil {
			t.Fatal(err)
		}
		got := warp.TunFindings(now)
		if (code == "") != (len(got) == 0) || (code != "" && got[0].Code != code) {
			t.Errorf("%s: %+v", state, got)
		}
	}
	// A failed trial is only shown on the Proxy tab and does not stick to the bell.
	for _, bad := range []string{fmt.Sprintf(`{"state":"failed","since":%d}`, now.Unix()-60), "", "bukan json", `{"state":"held"}`, fmt.Sprintf(`{"state":"held","since":%d}`, now.Unix()+3600)} {
		if err := os.WriteFile(warp.TunStatusFile, []byte(bad), 0o600); err != nil {
			t.Fatal(err)
		}
		if got := warp.TunFindings(now); got != nil {
			t.Errorf("%q: %+v", bad, got)
		}
	}
}
