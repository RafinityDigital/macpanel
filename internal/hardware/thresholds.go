package hardware

import (
	"encoding/json"
	"errors"
	"net/http"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Thresholds: the alert thresholds for the hardware. The defaults are educated guesses; change them after looking at the real history of the machine.
// Stored as JSON in the setting "hw_thresholds".
type Thresholds struct {
	CPUWarn   float64 `json:"cpu_warn"` // also applies to the GPU
	CPUBad    float64 `json:"cpu_bad"`
	SSDWarn   float64 `json:"ssd_warn"`
	SSDBad    float64 `json:"ssd_bad"`
	PressWarn float64 `json:"press_warn"`
	PressBad  float64 `json:"press_bad"`
	SwapMB    float64 `json:"swap_mb"`
}

const thresholdKey = "hw_thresholds"

func DefaultThresholds() Thresholds {
	return Thresholds{CPUWarn: 85, CPUBad: 95, SSDWarn: 70, SSDBad: 80, PressWarn: 80, PressBad: 90, SwapMB: 2048}
}

// Validate rejects values outside a sane range. The lower bound prevents an alert that is always on (e.g. 20 °C), the upper bound an alert that can never fire
// (e.g. 300 °C).
func (t Thresholds) Validate() error {
	pair := func(name string, w, b, lo, hi float64) error {
		if w < lo || b > hi || w != w || b != b {
			return errors.New(name + ": nilai harus di antara " + ftoa(lo) + " dan " + ftoa(hi))
		}
		if w >= b {
			return errors.New(name + ": batas 'perhatian' harus lebih rendah dari batas 'penting'")
		}
		return nil
	}
	if err := pair("suhu CPU/GPU", t.CPUWarn, t.CPUBad, 40, 120); err != nil {
		return err
	}
	if err := pair("suhu SSD", t.SSDWarn, t.SSDBad, 40, 110); err != nil {
		return err
	}
	if err := pair("tekanan memori", t.PressWarn, t.PressBad, 30, 100); err != nil {
		return err
	}
	if t.SwapMB < 256 || t.SwapMB > 65536 || t.SwapMB != t.SwapMB {
		return errors.New("swap: antara 256 dan 65536 MB")
	}
	return nil
}

func ftoa(v float64) string {
	b, _ := json.Marshal(v)
	return string(b)
}

// LoadThresholds reads the stored thresholds. Broken or invalid content falls back to the defaults, not zero (zero would trigger an alert on every reading).
func LoadThresholds(a *core.App) Thresholds {
	d := DefaultThresholds()
	raw := a.Store.Setting(thresholdKey, "")
	if raw == "" {
		return d
	}
	t := d // fields missing from the JSON keep their default
	if json.Unmarshal([]byte(raw), &t) != nil || t.Validate() != nil {
		return d
	}
	return t
}

// ThresholdsGet: GET /api/hw/thresholds (every role may read; only an admin changes them).
func ThresholdsGet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	core.WriteJSON(w, 200, map[string]any{"thresholds": LoadThresholds(a), "defaults": DefaultThresholds(), "can_edit": ss.Role == "admin" && ss.Via != "token"})
}

// ThresholdsSet: POST /api/hw/thresholds. The body {"reset":true} restores the defaults.
func ThresholdsSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	var in struct {
		Reset bool `json:"reset"`
		Thresholds
	}
	cur := LoadThresholds(a)
	in.Thresholds = cur
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Reset {
		if a.Store.SetSetting(thresholdKey, "") != nil {
			core.WriteError(w, 500, "gagal menyimpan")
			return
		}
		a.Store.Audit(ss.User, "hw_thresholds", "reset ke bawaan", a.ClientIP(r), a.Now())
		ThresholdsGet(a, w, r, ss)
		return
	}
	if err := in.Thresholds.Validate(); err != nil {
		core.WriteError(w, 400, err.Error())
		return
	}
	b, _ := json.Marshal(in.Thresholds)
	if a.Store.SetSetting(thresholdKey, string(b)) != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	a.Store.Audit(ss.User, "hw_thresholds", string(b), a.ClientIP(r), a.Now())
	ThresholdsGet(a, w, r, ss)
}
