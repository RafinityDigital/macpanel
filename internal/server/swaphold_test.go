package server_test

import (
	"encoding/json"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/hardware"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Swap > 1 GB dengan RAM longgar selama 30 menit: lonceng Peringatan menyebut pemegang terbesar dan menautkan ke kartu Memori.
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
		t.Fatal("sebelum 30 menit tidak boleh ada peringatan")
	}
	hardware.Sample(o.App, start.Add(hardware.SwapHoldFor))
	o.SetNow(start.Add(hardware.SwapHoldFor + time.Minute)) // lewat AlertsTTL: dihitung ulang
	a, ok := get()["hw-swaphold"]
	if !ok || a.Level != "warn" || a.Link != "#/sistem/memori/swap" || a.Code != "hw.swaphold" || a.Args["name"] != "MySQL 8.4" || a.Args["mb"] != "401" {
		t.Fatalf("peringatan swap tertinggal: %+v", a)
	}
}
