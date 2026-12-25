package hardware

import (
	"errors"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

func memSnap(swap, press float64) *Snapshot {
	s := snap(map[string]float64{"cpu": 50})
	s.Mem = &Mem{PressurePct: fl(press), SwapUsedMB: fl(swap)}
	return s
}

func byID(fs []Finding) map[string]Finding {
	m := map[string]Finding{}
	for _, f := range fs {
		m[f.ID] = f
	}
	return m
}

func TestSwapHoldFindingNeedsSwapFreeRAMAndThirtyMinutes(t *testing.T) {
	now := time.Unix(1010, 0)
	in := func(swap, press float64, since time.Duration, h *SwapHolder) map[string]Finding {
		hold := SwapHold{Holder: h}
		if since >= 0 {
			hold.Since = now.Add(-since)
		}
		return byID(Findings(Inputs{Th: DefaultThresholds(), Snap: memSnap(swap, press), Now: now, Hold: hold}))
	}
	mysql := &SwapHolder{Name: "mysqld", Label: "MySQL 8.4", Kind: "service", MB: 401}
	f, ok := in(1500, 20, SwapHoldFor, mysql)["hw-swaphold"]
	if !ok || f.Level != "warn" || f.Code != "hw.swaphold" || f.Link != SwapHoldLink || f.Args["name"] != "MySQL 8.4" || f.Args["mb"] != "401" || f.Args["v"] != "1500" {
		t.Fatalf("the holder should be named: %+v", f)
	}
	if f := in(1500, 20, time.Hour, nil)["hw-swaphold"]; f.Code != "hw.swaphold.anon" || f.Link != SwapHoldLink {
		t.Fatalf("without a holder that could be read: %+v", f)
	}
	for name, m := range map[string]map[string]Finding{
		"baru 29 menit":     in(1500, 20, SwapHoldFor-time.Minute, mysql),
		"tidak berlangsung": in(1500, 20, -1, mysql),
		"swap tepat 1 GB":   in(SwapHoldMB, 20, time.Hour, mysql),
		"RAM tidak longgar": in(1500, SwapHoldPressMax, time.Hour, mysql),
	} {
		if _, ok := m["hw-swaphold"]; ok {
			t.Errorf("%s: there must be no leftover swap alert", name)
		}
	}
}

// Only one swap alert: leftover swap replaces "Heavy swap use" when both apply.
func TestSwapHoldReplacesGenericSwapAlert(t *testing.T) {
	now := time.Unix(1010, 0)
	base := Inputs{Th: DefaultThresholds(), Snap: memSnap(3000, 20), Now: now}
	if m := byID(Findings(base)); m["hw-swap"].ID == "" || m["hw-swaphold"].ID != "" {
		t.Fatalf("not 30 minutes yet: should be only hw-swap, got %v", m)
	}
	base.Hold = SwapHold{Since: now.Add(-time.Hour)}
	if m := byID(Findings(base)); m["hw-swap"].ID != "" || m["hw-swaphold"].ID == "" {
		t.Fatalf("after 30 minutes: should be only hw-swaphold, got %v", m)
	}
	base.Snap = memSnap(3000, 85) // RAM under pressure: the normal swap alert stays
	if m := byID(Findings(base)); m["hw-swap"].ID == "" || m["hw-swaphold"].ID != "" {
		t.Fatalf("RAM under pressure: should be hw-swap, got %v", m)
	}
}

func TestSwapHoldTrackingResetsAndFetchesHolderOnce(t *testing.T) {
	a := &core.App{}
	swap, press := 1500.0, 20.0
	SetFetch(a, func() (Snapshot, error) {
		return Snapshot{Source: "none", Mem: &Mem{PressurePct: fl(press), SwapUsedMB: fl(swap)}}, nil // "none": without a Store
	}, nil)
	calls := 0
	SetHolderFetch(a, func() (SwapHolder, error) {
		calls++
		return SwapHolder{Name: "mysqld", Label: "MySQL 8.4", Kind: "service", MB: 401}, nil
	})
	t0 := time.Unix(1_800_000_000, 0)
	at := func(d time.Duration) time.Time { return t0.Add(d) }
	for d := time.Duration(0); d <= SwapHoldFor; d += SampleEvery {
		Sample(a, at(d))
	}
	h := CurrentHold(a)
	if !h.Since.Equal(t0) || h.Holder == nil || h.Holder.Display() != "MySQL 8.4" || calls != 1 {
		t.Fatalf("after 30 minutes: since=%v holder=%+v calls=%d", h.Since, h.Holder, calls)
	}
	Sample(a, at(SwapHoldFor+SampleEvery)) // the holder is still fresh: not read again
	if calls != 1 {
		t.Fatalf("the holder was read again too often: %d", calls)
	}
	for d := SwapHoldFor + 2*SampleEvery; d <= SwapHoldFor+swapHolderTTL; d += SampleEvery {
		Sample(a, at(d))
	}
	if calls != 2 {
		t.Fatalf("after %v the holder should be read again: %d", swapHolderTTL, calls)
	}
	press = 80 // RAM under pressure: the count breaks
	Sample(a, at(SwapHoldFor+swapHolderTTL+SampleEvery))
	if h := CurrentHold(a); !h.Since.IsZero() || h.Holder != nil {
		t.Fatalf("the end of the condition should clear the state: %+v", h)
	}
	press = 20
	Sample(a, at(2*time.Hour))
	Sample(a, at(2*time.Hour+StaleAfter+time.Second)) // a gap between samples: start over
	if h := CurrentHold(a); !h.Since.Equal(at(2*time.Hour + StaleAfter + time.Second)) {
		t.Fatalf("a gap between samples should start a new count: %v", h.Since)
	}
}

func TestSwapHoldHolderErrorKeepsAnonymousAndRetriesLater(t *testing.T) {
	a := &core.App{}
	SetFetch(a, func() (Snapshot, error) {
		return Snapshot{Source: "none", Mem: &Mem{PressurePct: fl(10), SwapUsedMB: fl(2000)}}, nil
	}, nil)
	calls := 0
	SetHolderFetch(a, func() (SwapHolder, error) { calls++; return SwapHolder{}, errors.New("top gagal") })
	t0 := time.Unix(1_800_000_000, 0)
	for d := time.Duration(0); d <= SwapHoldFor+SampleEvery; d += SampleEvery {
		Sample(a, t0.Add(d))
	}
	if h := CurrentHold(a); h.Holder != nil || calls != 1 {
		t.Fatalf("on an error there should be no holder and one attempt per TTL; holder=%+v calls=%d", h.Holder, calls)
	}
}
