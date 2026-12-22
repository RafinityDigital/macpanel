package warp

import (
	"encoding/json"
	"os"
	"path/filepath"
	"time"

	"github.com/roqianjas/macpanel/internal/core"
)

// Outage: proxy sistem dimatikan penjaga dan belum menyala lagi. Dibaca dari berkas status milik `lab warp`
// (murah, tanpa menjalankan proses), supaya peringatan muncul di semua halaman, bukan hanya di tab Proxy.
type Outage struct {
	OffAt time.Time
}

type Finding struct {
	ID, Level, Title, Detail string
	Code                     string
	Args                     map[string]any
}

func statePath(a *core.App) string {
	return filepath.Join(a.Home, ".config", "macminiops", "warp-sysproxy.json")
}

// OutageNow mengembalikan nil bila tidak ada catatan, catatannya sudah ditutup (proxy menyala lagi), atau berkasnya tidak terbaca.
func OutageNow(a *core.App) *Outage {
	b, err := os.ReadFile(statePath(a))
	if err != nil || len(b) > 1<<20 {
		return nil
	}
	var st struct {
		LastOff *struct {
			OffAt *float64 `json:"off_at"`
			OnAt  *float64 `json:"on_at"`
		} `json:"last_off"`
	}
	if json.Unmarshal(b, &st) != nil || st.LastOff == nil || st.LastOff.OffAt == nil || st.LastOff.OnAt != nil {
		return nil
	}
	at := *st.LastOff.OffAt
	if at <= 0 || at > float64(a.Now().Unix())+60 {
		return nil
	}
	return &Outage{OffAt: time.Unix(int64(at), 0)}
}

// Findings murni (tanpa I/O).
func Findings(o *Outage) []Finding {
	if o == nil {
		return nil
	}
	t := o.OffAt.Format("2006-01-02 15:04")
	return []Finding{{"warp-sysproxy-off", "warn", "Proxy sistem dimatikan penjaga", "sejak " + t + "; aplikasi keluar langsung tanpa proxy (IP asli terlihat)", "warp.autooff", map[string]any{"time": t}}}
}
