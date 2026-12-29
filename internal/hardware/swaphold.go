package hardware

import (
	"encoding/json"
	"errors"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// The "leftover swap" alert: a lot of swap is used although RAM is free, and it stays that way for a long time. Not a danger sign (leftover swap while RAM is
// free slows nothing down), but it tells which process holds it, so that the owner can restart that service at the right time. Fixed thresholds, not a setting.
const (
	SwapHoldMB       = 1024.0           // swap in use above this
	SwapHoldPressMax = 50.0             // memory pressure below this = free RAM > 50%
	SwapHoldFor      = 30 * time.Minute // has to last this long
	swapHolderTTL    = 5 * time.Minute  // the biggest holder is read again at most this often
	SwapHoldLink     = "#/sistem/memori/swap"
)

// SwapHolder: the biggest holder of compressed/swap memory according to `macpanel mem swap`.
type SwapHolder struct {
	Name  string  `json:"name"`
	Label string  `json:"label"`
	Kind  string  `json:"kind"`
	MB    float64 `json:"cmprs_mb"`
}

// Display: the human-readable name (the service label if there is one).
func (h SwapHolder) Display() string {
	if h.Label != "" {
		return h.Label
	}
	return h.Name
}

// SwapHold: since when the leftover swap condition has lasted without a break (zero = not going on now).
type SwapHold struct {
	Since  time.Time
	Holder *SwapHolder
}

// holding: the condition for one sample. Data that could not be read = no (not a guess).
func holding(m *Mem) bool {
	return m != nil && m.SwapUsedMB != nil && m.PressurePct != nil && *m.SwapUsedMB > SwapHoldMB && *m.PressurePct < SwapHoldPressMax
}

// trackHold updates the start of the condition from a new sample. A gap of more than StaleAfter between samples breaks the count, because the panel does not
// know what happened during that gap. Called with x.mu locked.
func (x *state) trackHold(prev *Snapshot, s *Snapshot, now time.Time) {
	gap := prev != nil && now.Unix()-prev.At > int64(StaleAfter.Seconds())
	switch {
	case !holding(s.Mem):
		x.holdSince, x.holder, x.holderAt = time.Time{}, nil, time.Time{}
	case x.holdSince.IsZero() || gap:
		x.holdSince, x.holder, x.holderAt = now, nil, time.Time{}
	}
}

// needHolder: the condition has lasted long enough, and the holder has not been read yet or is stale. Called with x.mu locked.
func (x *state) needHolder(now time.Time) bool {
	return !x.holdSince.IsZero() && now.Sub(x.holdSince) >= SwapHoldFor && (x.holderAt.IsZero() || now.Sub(x.holderAt) >= swapHolderTTL)
}

// SetHolderFetch replaces the source of the swap holder (tests). Nil goes back to `macpanel mem swap`.
func SetHolderFetch(a *core.App, f func() (SwapHolder, error)) {
	x := st(a)
	x.mu.Lock()
	x.holderFn = f
	x.mu.Unlock()
}

func holderLab(a *core.App) (SwapHolder, error) {
	res := a.RunLabTimeout([]string{"mem", "swap"}, "", 20*time.Second)
	if res.Code != 0 || res.TimedOut {
		return SwapHolder{}, errors.New("macpanel mem swap gagal")
	}
	var out struct {
		Holders []SwapHolder `json:"holders"`
	}
	if err := json.Unmarshal([]byte(res.Out), &out); err != nil {
		return SwapHolder{}, errors.New("keluaran macpanel mem swap bukan JSON")
	}
	if len(out.Holders) == 0 {
		return SwapHolder{}, errors.New("tidak ada pemegang swap")
	}
	h := out.Holders[0]
	h.Name, h.Label, h.Kind = store.Clean(h.Name, 60), store.Clean(h.Label, 60), store.Clean(h.Kind, 12)
	if h.Name == "" && h.Label == "" {
		return SwapHolder{}, errors.New("tidak ada pemegang swap")
	}
	return h, nil
}

// refreshHolder reads the biggest holder when needed. The outside process runs without holding the lock.
func refreshHolder(a *core.App, now time.Time) {
	x := st(a)
	x.mu.Lock()
	need, f, since := x.needHolder(now), x.holderFn, x.holdSince
	x.mu.Unlock()
	if !need {
		return
	}
	if f == nil {
		f = func() (SwapHolder, error) { return holderLab(a) }
	}
	h, err := f()
	x.mu.Lock()
	defer x.mu.Unlock()
	if !x.holdSince.Equal(since) { // the condition changed during the read: drop the result
		return
	}
	x.holderAt = now
	if err == nil {
		x.holder = &h
	}
}

// CurrentHold: a copy of the leftover swap state for Findings.
func CurrentHold(a *core.App) SwapHold {
	x := st(a)
	x.mu.Lock()
	defer x.mu.Unlock()
	h := SwapHold{Since: x.holdSince}
	if x.holder != nil {
		c := *x.holder
		h.Holder = &c
	}
	return h
}
