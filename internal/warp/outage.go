package warp

import (
	"encoding/json"
	"os"
	"path/filepath"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// Outage: the guard turned the system proxy off and it is not on again yet, or (Held) strict mode is holding its traffic. Read from the state file `macpanel warp`
// writes (cheap, no process is started), so that the alert shows up on every page and not only on the Proxy tab.
type Outage struct {
	OffAt time.Time
	Held  bool
	// TunOffAt: All apps has been off since it was set up again while it was on. Zero = this is not the case.
	TunOffAt time.Time
}

type Finding struct {
	ID, Level, Title, Detail string
	Code                     string
	Args                     map[string]any
}

func statePath(a *core.App) string {
	return filepath.Join(a.Home, ".config", "macminiops", "warp-sysproxy.json")
}

// tunSetupMax mirrors SETUP_S in tun.py: a repeated setup that takes longer than this was cut off, so nothing is left that would turn it on again.
const tunSetupMax = 15 * time.Minute

// tunLostAt reads the note of `macpanel tun setup` (NOTE in tun.py). The root side itself only knows "off", which is not an outage.
func tunLostAt(a *core.App) time.Time {
	b, err := os.ReadFile(filepath.Join(a.Home, ".config", "macminiops", "tun-setup.json"))
	if err != nil || len(b) > 1<<12 {
		return time.Time{}
	}
	var n struct {
		At  float64 `json:"at"`
		Why string  `json:"why"`
	}
	if json.Unmarshal(b, &n) != nil || n.At <= 0 {
		return time.Time{}
	}
	at := time.Unix(int64(n.At), 0)
	if age := a.Now().Sub(at); age < -time.Minute || (n.Why == "" && age < tunSetupMax) {
		return time.Time{}
	}
	return at
}

// OutageNow returns nil when there is no record, when the record is closed (the proxy is on again), or when the file cannot be read.
func OutageNow(a *core.App) *Outage {
	o := sysproxyOutage(a)
	if o != nil && !o.Held && tunCovers(a.Now()) { // no app depends on the system proxy then, so its being off is not an outage
		o = nil
	}
	if at := tunLostAt(a); !at.IsZero() {
		if o == nil {
			o = &Outage{}
		}
		o.TunOffAt = at
	}
	return o
}

func sysproxyOutage(a *core.App) *Outage {
	b, err := os.ReadFile(statePath(a))
	if err != nil || len(b) > 1<<20 {
		return nil
	}
	var st struct {
		LastOff *struct {
			OffAt *float64 `json:"off_at"`
			OnAt  *float64 `json:"on_at"`
		} `json:"last_off"`
		Held *struct {
			At *float64 `json:"at"`
		} `json:"held"`
	}
	if json.Unmarshal(b, &st) != nil {
		return nil
	}
	now := float64(a.Now().Unix())
	if st.Held != nil && st.Held.At != nil && *st.Held.At > 0 && *st.Held.At <= now+60 {
		return &Outage{OffAt: time.Unix(int64(*st.Held.At), 0), Held: true}
	}
	if st.LastOff == nil || st.LastOff.OffAt == nil || st.LastOff.OnAt != nil {
		return nil
	}
	at := *st.LastOff.OffAt
	if at <= 0 || at > now+60 {
		return nil
	}
	return &Outage{OffAt: time.Unix(int64(at), 0)}
}

// Findings is pure (no I/O).
func Findings(o *Outage) []Finding {
	if o == nil {
		return nil
	}
	if !o.TunOffAt.IsZero() {
		t := o.TunOffAt.Format("2006-01-02 15:04")
		rest := *o
		rest.TunOffAt = time.Time{}
		return append(Findings(&rest), Finding{"tun-failed", "warn", "Cakupan Semua aplikasi berhenti", "sejak " + t + "; aplikasi keluar tanpa proxy", "tun.failed", map[string]any{"time": t}})
	}
	if o.OffAt.IsZero() {
		return nil
	}
	t := o.OffAt.Format("2006-01-02 15:04")
	if o.Held {
		return []Finding{{"warp-sysproxy-held", "warn", "Mode ketat menahan lalu lintas", "sejak " + t + "; koneksi proxy tidak menjawab, jadi aplikasi yang memakai proxy sistem kehilangan internet", "warp.held", map[string]any{"time": t}}}
	}
	return []Finding{{"warp-sysproxy-off", "warn", "Proxy sistem dimatikan penjaga", "sejak " + t + "; aplikasi keluar langsung tanpa proxy", "warp.autooff", map[string]any{"time": t}}}
}
