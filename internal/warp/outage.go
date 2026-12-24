package warp

import (
	"encoding/json"
	"os"
	"path/filepath"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// Outage: proxy sistem dimatikan penjaga dan belum menyala lagi, atau (Held) mode ketat sedang menahan lalu lintasnya. Dibaca dari berkas status milik `lab warp`
// (murah, tanpa menjalankan proses), supaya peringatan muncul di semua halaman, bukan hanya di tab Proxy.
type Outage struct {
	OffAt time.Time
	Held  bool
	// TunOffAt: Semua aplikasi mati sejak disiapkan ulang selagi menyala. Nol = tidak.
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

// tunSetupMax mencerminkan SETUP_S di tun.py: penyiapan ulang yang lebih lama dari ini sudah terputus, jadi tidak ada lagi yang menyalakannya.
const tunSetupMax = 15 * time.Minute

// tunLostAt membaca catatan `lab tun setup` (NOTE di tun.py). Sisi root sendiri hanya tahu "mati", yang bukan gangguan.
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

// OutageNow mengembalikan nil bila tidak ada catatan, catatannya sudah ditutup (proxy menyala lagi), atau berkasnya tidak terbaca.
func OutageNow(a *core.App) *Outage {
	o := sysproxyOutage(a)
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

// Findings murni (tanpa I/O).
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
