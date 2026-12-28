package server_test

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/traffic"
)

// The page has to show which address a visitor really has, and whether a blocked one ever met anybody.
func TestWAFShowsTheRealVisitorsAndWhatABlockDoes(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	f, now := traffic.LogFile(o.App), o.App.Now()
	if err := os.MkdirAll(filepath.Dir(f), 0o755); err != nil {
		t.Fatal(err)
	}
	v6 := "2001:db8:39f4:137d::1f1:1fb"
	log := strings.Repeat("x", 3<<20) + "\n" + // older lines beyond the part that is read
		logLine(now.Add(-25*time.Hour), "toko.lab", "198.51.100.77", "/", 200, "", "", "PASSED") +
		logLine(now.Add(-3*time.Minute), "toko.public.invalid", v6, "/", 200, "", "", "PASSED") +
		logLine(now.Add(-2*time.Minute), "blog.lab", v6, "/reset?token=RAHASIA123", 200, "", "", "PASSED") +
		logLine(now.Add(-time.Minute), "toko.lab", "203.0.113.5", "/", 403, "", "ip", "") +
		logLine(now, "toko.lab", "203.0.113.5", "/", 403, "", "ip", "") +
		logLine(now, "../x", "198.51.100.1", "/", 200, "", "", "") + "{\"t\":"
	if err := os.WriteFile(f, []byte(log), 0o600); err != nil {
		t.Fatal(err)
	}
	o.SetLab("#!/bin/sh\necho '" + `{"on":true,"rates":[2],"sites":[{"name":"toko","covered":false}],"ips":[{"ip":"203.0.113.0/24","act":"deny"},{"ip":"203.0.113.9","act":"allow"},{"ip":"104.28.213.128","act":"deny"},{"ip":"2001:db8::/32","act":"allow"},{"ip":"rusak"}]}` + "'\n")
	code, body := o.GetJSON("/api/waf?days=1")
	var d struct {
		Visitors []struct {
			IP, Act, UA string
			Sites       []string
			N, Last     int64
			CC          string
		}
		IPs []struct {
			IP            string
			Stopped, Last int64
			Seen          bool
		}
		Sites []struct{ Covered bool }
	}
	if code != 200 || json.Unmarshal([]byte(body), &d) != nil || strings.Contains(body, "RAHASIA123") {
		t.Fatalf("%d %s", code, body)
	}
	if got := fmt.Sprint(d.Visitors); got != fmt.Sprintf("[{203.0.113.5 deny Mozilla/5.0 [toko] 2 %d } {%s allow Mozilla/5.0 [blog toko] 2 %d }]", now.Unix(), v6, now.Add(-2*time.Minute).Unix()) {
		t.Errorf("visitors: %s", got)
	}
	if got := fmt.Sprint(d.IPs); got != fmt.Sprintf("[{203.0.113.0/24 2 %d true} {203.0.113.9 0 0 false} {104.28.213.128 0 0 false} {2001:db8::/32 0 0 true} {rusak 0 0 false}]", now.Unix()) {
		t.Errorf("list: %s", got)
	}
	if len(d.Sites) != 1 || d.Sites[0].Covered {
		t.Errorf("%+v", d.Sites)
	}
}
