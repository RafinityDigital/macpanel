package overview

import (
	"encoding/json"
	"slices"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/exposure"
	"github.com/RafinityDigital/macpanel/internal/hardware"
	"github.com/RafinityDigital/macpanel/internal/netmon"
	"github.com/RafinityDigital/macpanel/internal/system"
)

// A source that cannot be read right now (failed command, stale sample, panel just started) says nothing about its state. The last known alerts of that source
// are kept: removing them would show as "recovered", in the panel and on the phone.

const (
	svcUnread      = "svc-unread"
	volUnread      = "disks-unread"
	svcUnreadAfter = 2 * time.Minute  // the service list unreadable for this long = an alert of its own (in the panel only, not to the phone)
	silentAfter    = 15 * time.Minute // a monitor that has not taken a single sample for this long since the panel started = stopped
)

// sources: the state of the sources between computations.
type sources struct {
	mu      sync.Mutex
	started time.Time // the first computation of this process
	svcBad  time.Time // since when the service list cannot be read (zero = readable)
}

// unread: the IDs of alerts whose source could not be read in this computation.
type unread struct{ prefixes, ids []string }

func (u *unread) prefix(p ...string) { u.prefixes = append(u.prefixes, p...) }
func (u *unread) id(p ...string)     { u.ids = append(u.ids, p...) }

func (u *unread) has(id string) bool {
	return slices.Contains(u.ids, id) || slices.ContainsFunc(u.prefixes, func(p string) bool { return strings.HasPrefix(id, p) })
}

// keep adds the last alerts whose source could not be read and that are not in the new list.
func (u *unread) keep(out, prev []Alert) []Alert {
	have := map[string]bool{}
	for _, x := range out {
		have[x.ID] = true
	}
	for _, x := range prev {
		if !have[x.ID] && u.has(x.ID) {
			have[x.ID] = true
			out = append(out, x)
		}
	}
	return out
}

func activeIn(l []Alert, id string) bool {
	return slices.ContainsFunc(l, func(x Alert) bool { return x.ID == id })
}

// lastKnown: the active alerts according to the previous computation, or (panel just started) according to the stored history.
func lastKnown(a *core.App, cache []Alert) []Alert {
	if cache != nil {
		return cache
	}
	out := []Alert{}
	for _, e := range a.Store.AlertHistory() {
		var x Alert
		if e.Ended == 0 && json.Unmarshal(e.Body, &x) == nil && x.ID != "" && x.ID != svcUnread && x.ID != volUnread {
			out = append(out, x)
		}
	}
	return out
}

// services records the result of reading the service list and returns its alert once it has failed for too long.
func (s *sources) services(now time.Time, err error, u *unread) []Alert {
	s.mu.Lock()
	defer s.mu.Unlock()
	if err == nil {
		s.svcBad = time.Time{}
		return nil
	}
	u.prefix("svc-")
	if s.svcBad.IsZero() {
		s.svcBad = now
	}
	if now.Sub(s.svcBad) < svcUnreadAfter {
		return nil
	}
	at := s.svcBad.Format("15:04")
	return []Alert{coded(Alert{ID: svcUnread, Level: "warn", Title: "Status layanan tidak terbaca", Detail: "Gagal sejak pukul " + at + "; yang tampil adalah status terakhir", Link: "#/aplikasi", Local: true}, "svc.unread", map[string]any{"time": at})}
}

// disksUnread: the disk list has been unreadable for some time (usually one stuck external disk). The screen keeps showing the last state, so it must be said.
func disksUnread(a *core.App, now, started time.Time) []Alert {
	at := system.VolumesRead(a)
	if at.IsZero() {
		at = started
	}
	if now.Sub(at) < silentAfter {
		return nil
	}
	h := at.In(now.Location()).Format("15:04")
	return []Alert{coded(Alert{ID: volUnread, Level: "warn", Title: "Daftar disk tidak terbaca", Detail: "Gagal sejak pukul " + h + "; yang tampil adalah keadaan terakhir. Periksa disk eksternal yang macet.", Link: "#/pantau", Local: true}, "vol.unread", map[string]any{"time": h})}
}

func (s *sources) since(now time.Time) time.Time {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.started.IsZero() {
		s.started = now
	}
	return s.started
}

func unreadSystem(si *system.SystemInfo, u *unread) {
	if si.DiskTotal == 0 {
		u.id("disk")
	}
	if si.Mem == 0 {
		u.id("mem")
	}
	if si.BackupUnknown {
		u.id("backup", "backup-disk", "backup-partial", "offsite")
	}
	if !slices.ContainsFunc(si.Volumes, func(v system.Volume) bool { return v.Mount == system.DataMount }) {
		u.prefix("vol-", "smart-")
	}
}

// hardwareInputs: the input for the hardware findings, adjusted to what was already known before the panel restarted.
func hardwareInputs(a *core.App, started time.Time, prev []Alert, u *unread) hardware.Inputs {
	in := hardware.InputsNow(a)
	if in.Snap == nil && in.Now.Sub(started) >= silentAfter {
		in.Snap, in.Stale = &hardware.Snapshot{At: started.Unix()}, true
	}
	if in.Snap == nil || in.Stale || in.Snap.Source == "none" {
		u.prefix("hw-temp-", "hw-throttle", "hw-mempress", "hw-swap")
	}
	if in.SSD == nil {
		u.id("hw-smart", "hw-diskforecast")
	}
	// The 30 minutes for "left in swap" are counted in memory. What was already reported and is still going on does not have to prove it from zero.
	if h := in.Now.Add(-hardware.SwapHoldFor); !in.Hold.Since.IsZero() && in.Hold.Since.After(h) && activeIn(prev, "hw-swaphold") {
		in.Hold.Since = h
	}
	return in
}

func netInputs(a *core.App, started time.Time, u *unread) netmon.Inputs {
	in := netmon.InputsNow(a)
	if in.Snap == nil && in.Now.Sub(started) >= silentAfter {
		in.Snap, in.Stale = &netmon.Snapshot{At: started.Unix()}, true
	}
	if in.Snap == nil || in.Stale {
		u.prefix("net-")
	}
	return in
}

func exposureInputs(a *core.App, started time.Time, u *unread) exposure.Inputs {
	in := exposure.InputsNow(a)
	if in.Snap == nil && in.Now.Sub(started) >= silentAfter {
		in.Snap, in.Stale = &exposure.Snapshot{At: started.Unix()}, true
	}
	if in.Snap == nil || in.Stale {
		u.prefix("exposure-")
		return in
	}
	// The two confirming samples are counted in memory. What was already reported and still looks open does not need to be confirmed again.
	sure := in
	sure.Counts = map[string]int{}
	for _, l := range in.Snap.Listeners {
		sure.Counts[exposure.Key(l)] = exposure.ConfirmSamples
	}
	for _, f := range exposure.Findings(sure) {
		u.id(f.ID)
	}
	return in
}
