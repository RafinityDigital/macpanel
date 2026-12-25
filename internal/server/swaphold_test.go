package server_test

import (
	"encoding/json"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/hardware"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Swap > 1 GB with plenty of free RAM for 30 minutes: the Alerts bell names the largest holder and links to the Memory card.
func TestSwapHoldAlertNamesHolderAndLinksToMemoryCard(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	hardware.SetFetch(o.App, func() (hardware.Snapshot, error) {
		s := goodSnap(50)
		s.Mem = &hardware.Mem{PressurePct: f64(20), SwapUsedMB: f64(1400)}
		return s, nil
	}, nil)
	hardware.SetHolderFetch(o.App, func() (hardware.SwapHolder, error) {
		return hardware.SwapHolder{Name: "mysqld", Label: "MySQL 8.4", Kind: "service", MB: 401}, nil
	})
	type alert struct {
		ID, Level, Link, Code string
		Args                  map[string]any
	}
	get := func() map[string]alert {
		w := o.Do("GET", "/api/alerts", "", o.Cookie, "", nil)
		var r struct{ Alerts []alert }
		if err := json.Unmarshal(w.Body.Bytes(), &r); err != nil || w.Code != 200 {
			t.Fatalf("%d %s", w.Code, w.Body.String())
		}
		m := map[string]alert{}
		for _, a := range r.Alerts {
			m[a.ID] = a
		}
		return m
	}
	start := o.Now()
	for d := time.Duration(0); d < hardware.SwapHoldFor; d += hardware.SampleEvery {
		hardware.Sample(o.App, start.Add(d))
	}
	o.SetNow(start.Add(hardware.SwapHoldFor - time.Second))
	if _, ok := get()["hw-swaphold"]; ok {
		t.Fatal("there must be no alert before 30 minutes")
	}
	hardware.Sample(o.App, start.Add(hardware.SwapHoldFor))
	o.SetNow(start.Add(hardware.SwapHoldFor + time.Minute)) // past AlertsTTL: computed again
	a, ok := get()["hw-swaphold"]
	if !ok || a.Level != "warn" || a.Link != "#/sistem/memori/swap" || a.Code != "hw.swaphold" || a.Args["name"] != "MySQL 8.4" || a.Args["mb"] != "401" {
		t.Fatalf("leftover swap alert: %+v", a)
	}
}
