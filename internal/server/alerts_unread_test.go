package server_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/exposure"
	"github.com/RafinityDigital/macpanel/internal/hardware"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Redis is down; while the file `rusak` exists, `macpanel service list` itself fails.
const redisDown = `case "$1 $2" in "service list") [ -f "$(dirname "$0")/rusak" ] && exit 1; [ -f "$(dirname "$0")/hidup" ] && s=running || s=stopped; printf '[{"id":"redis","label":"Redis","state":"%s","installed":true,"ctl":true,"optional":false}]' $s;; *) echo ok;; esac`

// alertIDs: the active alerts after time moved forward by d.
func alertIDs(t *testing.T, o interface {
	GetJSON(string) (int, string)
}) map[string]string {
	t.Helper()
	var r struct{ Alerts []struct{ ID, Detail string } }
	if c, b := o.GetJSON("/api/alerts"); c != 200 || json.Unmarshal([]byte(b), &r) != nil {
		t.Fatalf("alerts: %d %s", c, b)
	}
	out := map[string]string{}
	for _, a := range r.Alerts {
		out[a.ID] = a.Detail
	}
	return out
}

func touch(t *testing.T, p string, on bool) {
	t.Helper()
	if on {
		if err := os.WriteFile(p, nil, 0o600); err != nil {
			t.Fatal(err)
		}
		return
	}
	_ = os.Remove(p)
}

// A service list that could not be read used to count as "nothing is down": its alerts disappeared and the phone got a false "recovered" message.
func TestUnreadableServiceListIsNotARecovery(t *testing.T) {
	o := testenv.NewOpsEnv(t, redisDown)
	f := newFakeNtfy(t)
	overview.SetNotifyHTTP(o.App, f.srv.Client(), true)
	broken, up := filepath.Join(o.Home, "rusak"), filepath.Join(o.Home, "hidup")
	touch(t, up, true)
	o.Stepup()
	if c, b := o.Post("/api/notify", `{"server":"`+f.srv.URL+`","topic":"`+topic+`","min":"bad","enabled":true}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	tick := func() {
		o.Advance(61 * time.Second)
		overview.NotifyTick(o.App, o.Now())
	}
	tick()
	touch(t, up, false)
	tick()
	tick()
	if f.n() != 1 || !strings.Contains(f.last().Title, "Redis tidak berjalan") {
		t.Fatalf("the alert for Redis being down should be sent: %d %+v", f.n(), f.last())
	}
	touch(t, broken, true)
	tick()
	if ids := alertIDs(t, o); ids["svc-redis"] == "" {
		t.Fatalf("an unreadable status is not a recovery: %v", ids)
	}
	if f.n() != 1 {
		t.Fatalf("false recovered message: %+v", f.last())
	}
	for _, e := range o.App.Store.AlertHistory() {
		if strings.Contains(string(e.Body), "svc-redis") && e.Ended != 0 {
			t.Fatalf("the history entry was closed although it has not recovered: %+v", e)
		}
	}
	tick()
	tick()
	if ids := alertIDs(t, o); ids["svc-unread"] == "" || ids["svc-redis"] == "" {
		t.Fatalf("a prolonged read failure should show up on its own: %v", ids)
	}
	touch(t, broken, false)
	touch(t, up, true)
	tick()
	if ids := alertIDs(t, o); len(ids) != 1 || ids["backup"] == "" { // the test env has no backup yet
		t.Fatalf("once it can be read and is running, both should be gone: %v", ids)
	}
	if !strings.HasPrefix(f.last().Title, "MacPanel pulih: Redis") {
		t.Fatalf("a real recovery should still be sent: %+v", f.last())
	}
}

func TestOneFailedServiceReadRaisesNothingNew(t *testing.T) {
	o := testenv.NewOpsEnv(t, redisDown)
	touch(t, filepath.Join(o.Home, "rusak"), true)
	if ids := alertIDs(t, o); ids["svc-unread"] != "" || ids["svc-redis"] != "" {
		t.Fatalf("one brief failure should not be an alert yet: %v", ids)
	}
}

// Monitoring that stopped does not mean that what it monitors got better.
func TestStaleHardwareSampleKeepsTheLastAlert(t *testing.T) {
	n, tick, _, _, oi := setupNotify(t, "bad")
	a := testenv.AppOf(oi)
	tick(50)
	tick(97)
	tick(97)
	if n.f.n() != 1 {
		t.Fatalf("precondition: %d", n.f.n())
	}
	for i := 0; i < 4; i++ { // no new sample: past the stale limit (2 minutes)
		now := a.Now().Add(time.Duration(i+1) * time.Minute)
		a.Now = func() time.Time { return now }
		overview.NotifyTick(a, now)
	}
	if n.f.n() != 1 {
		t.Fatalf("the sensor stopped, the temperature did not drop: %+v", n.f.last())
	}
	list, _ := overview.CurrentAlerts(a)
	got := map[string]bool{}
	for _, x := range list {
		got[x.ID] = true
	}
	if !got["hw-temp-cpu"] || !got["hw-stale"] {
		t.Fatalf("both should show: %+v", list)
	}
}

func openAlert(a overview.Alert) store.AlertNow {
	b, _ := json.Marshal(a)
	return store.AlertNow{ID: a.ID, Level: a.Level, Body: string(b)}
}

func openRedis() exposure.Listener {
	yes := true
	return exposure.Listener{Proc: "redis-server", Bind: "*", Port: 6379, Scope: "all", LanReachable: &yes}
}

// The panel restarts (deploy, update): an open service that was already confirmed and is still visible must not disappear until the second confirmation
// 5 minutes later and then be sent again as a new problem.
func TestRestartDoesNotForgetAConfirmedExposure(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	f := newFakeNtfy(t)
	overview.SetNotifyHTTP(o.App, f.srv.Client(), true)
	snap := exposure.Snapshot{At: o.Now().Unix(), Listeners: []exposure.Listener{openRedis()}}
	exposure.SetFetch(o.App, func() (exposure.Snapshot, error) { snap.At = o.Now().Unix(); return snap, nil })
	in := exposure.Inputs{Snap: &snap, Counts: map[string]int{exposure.Key(snap.Listeners[0]): exposure.ConfirmSamples}, Now: o.Now()}
	fs := exposure.Findings(in)
	if len(fs) != 1 {
		t.Fatalf("precondition: %+v", fs)
	}
	id := fs[0].ID
	// The state the previous process left behind.
	o.App.Store.TrackAlerts(o.Now().Unix(), []store.AlertNow{openAlert(overview.Alert{ID: id, Level: "bad", Title: fs[0].Title, Detail: fs[0].Detail})})
	o.App.Store.SetSetting("notify_state", `{"`+id+`":{"level":"bad","title":"Redis","seen":9,"sent_at":`+testenv.Itoa(o.Now().Unix())+`}}`)
	o.Stepup()
	if c, b := o.Post("/api/notify", `{"server":"`+f.srv.URL+`","topic":"`+topic+`","min":"bad"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	o.App.Store.SetSetting("notify_enabled", "1") // already on before the panel restarted
	step := func() {
		o.Advance(61 * time.Second)
		overview.NotifyTick(o.App, o.Now())
	}
	step() // there is not even a first sample yet
	if ids := alertIDs(t, o); ids[id] == "" || f.n() != 0 {
		t.Fatalf("not checked yet does not mean closed: %v, %d messages %+v", ids, f.n(), f.last())
	}
	exposure.Sample(o.App, o.Now())
	step() // one sample: still open, not twice yet
	if ids := alertIDs(t, o); ids[id] == "" || f.n() != 0 {
		t.Fatalf("it still looks open: %v, %d messages %+v", ids, f.n(), f.last())
	}
	snap.Listeners = nil
	exposure.Sample(o.App, o.Now())
	step()
	if ids := alertIDs(t, o); ids[id] != "" || f.n() != 1 || !strings.HasPrefix(f.last().Title, "MacPanel pulih:") {
		t.Fatalf("what is really closed should disappear: %v %d %+v", ids, f.n(), f.last())
	}
}

func TestMarkingAnExposureAsNormalClearsItAtOnce(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	l := openRedis()
	exposure.SetFetch(o.App, func() (exposure.Snapshot, error) {
		return exposure.Snapshot{At: o.Now().Unix(), Listeners: []exposure.Listener{l}}, nil
	})
	exposure.Sample(o.App, o.Now())
	exposure.Sample(o.App, o.Now())
	if len(alertIDs(t, o)) < 2 { // backup + exposure
		t.Fatal("precondition: the exposure should show")
	}
	o.Stepup()
	if c, b := o.Post("/api/exposure/allow", `{"entry":"`+exposure.Key(l)+`"}`); c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	o.Advance(overview.AlertsTTL + time.Second)
	for id := range alertIDs(t, o) {
		if strings.HasPrefix(id, "exposure") {
			t.Fatalf("what was marked as intended must not be kept: %s", id)
		}
	}
}

// Memory left in swap raises an alert after 30 minutes; a restarted panel does not start that count from zero again.
func TestRestartKeepsTheSwapHoldAlertWhileItStillHolds(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	swap, press := 4000.0, 20.0
	hardware.SetFetch(o.App, func() (hardware.Snapshot, error) {
		s := goodSnap(40)
		s.At = o.Now().Unix()
		s.Mem = &hardware.Mem{SwapUsedMB: &swap, PressurePct: &press}
		return s, nil
	}, nil)
	o.App.Store.TrackAlerts(o.Now().Unix(), []store.AlertNow{openAlert(overview.Alert{ID: "hw-swaphold", Level: "warn", Title: "Swap", Detail: "x"})})
	hardware.Sample(o.App, o.Now())
	ids := alertIDs(t, o)
	if ids["hw-swaphold"] == "" || ids["hw-swap"] != "" {
		t.Fatalf("there should be one swap alert, the old one: %v", ids)
	}
	swap = 0
	o.Advance(overview.AlertsTTL + time.Second)
	hardware.Sample(o.App, o.Now())
	if ids := alertIDs(t, o); ids["hw-swaphold"] != "" {
		t.Fatalf("swap is empty: %v", ids)
	}
}

// A monitor that never succeeded since the panel started used to say nothing: the screen looked clean although nothing was checked.
func TestMonitorsThatNeverSampledSayso(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	stale := []string{"hw-stale", "net-stale", "exposure-stale"}
	ids := alertIDs(t, o)
	for _, id := range stale {
		if ids[id] != "" {
			t.Fatalf("the panel just started, it is too early: %v", ids)
		}
	}
	o.Advance(16 * time.Minute)
	ids = alertIDs(t, o)
	for _, id := range stale {
		if ids[id] != "sampel terakhir 16 menit lalu" {
			t.Fatalf("%s: %v", id, ids)
		}
	}
}
