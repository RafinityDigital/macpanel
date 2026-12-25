package hardware

import (
	"fmt"
	"time"
)

// The thresholds for temperature, memory pressure and swap are in thresholds.go (the owner can change them).
const (
	ForecastWarnDays = 14.0
	ForecastBadDays  = 3.0
	forecastMinR2    = 0.5
)

// Finding: a derived alert; overview turns it into an Alert (a domain must not import overview).
// Code + Args: a stable translation key for the UI (Title/Detail stay in Indonesian, as the fallback and for notifications).
type Finding struct {
	ID, Level, Title, Detail string
	Code                     string
	Args                     map[string]any
	// Link: a specific target in the UI; empty = the Monitoring page.
	Link string
}

type Inputs struct {
	Snap     *Snapshot
	Stale    bool
	SSD      *SSD
	Forecast Forecast
	Th       Thresholds
	Now      time.Time
	Hold     SwapHold
}

func level(v, warn, bad float64) string {
	switch {
	case v >= bad:
		return "bad"
	case v >= warn:
		return "warn"
	}
	return ""
}

// Findings is pure (no I/O), so that it is easy to test.
func Findings(in Inputs) []Finding {
	out := []Finding{}
	add := func(id, lv, title, detail, code string, args map[string]any) {
		if lv != "" {
			out = append(out, Finding{ID: id, Level: lv, Title: title, Detail: detail, Code: code, Args: args})
		}
	}
	if s := in.Snap; s != nil {
		switch {
		case in.Stale:
			mins := (in.Now.Unix() - s.At) / 60
			add("hw-stale", "warn", "Pemantauan perangkat keras berhenti", fmt.Sprintf("sampel terakhir %d menit lalu", mins), "hw.stale", map[string]any{"n": mins})
		case s.Source == "none":
			d, code, args := "tidak ada sumber suhu", "hw.nosensor", map[string]any(nil)
			if len(s.Errors) > 0 {
				d, code, args = s.Errors[len(s.Errors)-1], "hw.nosensor.err", map[string]any{"err": s.Errors[len(s.Errors)-1]}
			}
			add("hw-nosensor", "warn", "Sensor suhu tidak terbaca", d, code, args)
		default:
			for _, c := range []struct {
				key, name string
				warn, bad float64
			}{{"cpu", "CPU", in.Th.CPUWarn, in.Th.CPUBad}, {"gpu", "GPU", in.Th.CPUWarn, in.Th.CPUBad}, {"ssd", "SSD", in.Th.SSDWarn, in.Th.SSDBad}} {
				if v, ok := s.Temps[c.key]; ok {
					add("hw-temp-"+c.key, level(v, c.warn, c.bad), "Suhu "+c.name+" tinggi", fmt.Sprintf("%.0f °C", v), "hw.temp", map[string]any{"name": c.name, "v": fmt.Sprintf("%.0f", v)})
				}
			}
			if s.Thermal != nil && s.Thermal.Throttled {
				add("hw-throttle", "bad", "macOS membatasi kecepatan CPU", fmt.Sprintf("batas kecepatan %d%% karena panas", s.Thermal.SpeedLimit), "hw.throttle", map[string]any{"limit": s.Thermal.SpeedLimit})
			}
			if s.Mem != nil {
				if s.Mem.PressurePct != nil {
					add("hw-mempress", level(*s.Mem.PressurePct, in.Th.PressWarn, in.Th.PressBad), "Tekanan memori tinggi", fmt.Sprintf("%.0f%%", *s.Mem.PressurePct), "hw.mempress", map[string]any{"v": fmt.Sprintf("%.0f", *s.Mem.PressurePct)})
				}
				hold := holding(s.Mem) && !in.Hold.Since.IsZero() && in.Now.Sub(in.Hold.Since) >= SwapHoldFor
				if hold {
					// Replaces hw-swap: only one swap alert, the one that names the holder and links to the Memory card.
					v := fmt.Sprintf("%.0f", *s.Mem.SwapUsedMB)
					if h := in.Hold.Holder; h != nil {
						mb := fmt.Sprintf("%.0f", h.MB)
						out = append(out, Finding{ID: "hw-swaphold", Level: "warn", Title: "Swap " + v + " MB tertinggal walau RAM longgar",
							Detail: "Pemegang terbesar: " + h.Display() + " (" + mb + " MB terkompresi/swap). Mulai ulang atau tutup bila sempat; tidak mendesak.",
							Code:   "hw.swaphold", Args: map[string]any{"v": v, "name": h.Display(), "mb": mb}, Link: SwapHoldLink})
					} else {
						out = append(out, Finding{ID: "hw-swaphold", Level: "warn", Title: "Swap " + v + " MB tertinggal walau RAM longgar",
							Detail: "Lihat pemegangnya di Sistem, Memori. Tidak mendesak.", Code: "hw.swaphold.anon", Args: map[string]any{"v": v}, Link: SwapHoldLink})
					}
				}
				if !hold && s.Mem.SwapUsedMB != nil && *s.Mem.SwapUsedMB >= in.Th.SwapMB {
					add("hw-swap", "warn", "Swap banyak terpakai", fmt.Sprintf("%.0f MB", *s.Mem.SwapUsedMB), "hw.swap", map[string]any{"v": fmt.Sprintf("%.0f", *s.Mem.SwapUsedMB)})
				}
			}
		}
	}
	if d := in.SSD; d != nil {
		switch d.Smart {
		case "", "Verified", "Not Supported":
		default:
			add("hw-smart", "bad", "SSD melaporkan masalah (SMART)", "status: "+d.Smart, "hw.smart", map[string]any{"status": d.Smart})
		}
	}
	if f := in.Forecast; f.OK && f.DaysToFull != nil && f.R2 >= forecastMinR2 {
		switch d := *f.DaysToFull; {
		case d < ForecastBadDays:
			out = append(out, Finding{ID: "hw-diskforecast", Level: "bad", Title: "Disk diperkirakan penuh sangat segera", Detail: fmt.Sprintf("sekitar %.0f hari lagi (tren %.2f%%/hari)", d, f.PctPerDay), Code: "hw.diskforecast.bad", Args: map[string]any{"d": fmt.Sprintf("%.0f", d), "pct": fmt.Sprintf("%.2f", f.PctPerDay)}})
		case d < ForecastWarnDays:
			out = append(out, Finding{ID: "hw-diskforecast", Level: "warn", Title: "Disk diperkirakan penuh dalam waktu dekat", Detail: fmt.Sprintf("sekitar %.0f hari lagi (tren %.2f%%/hari)", d, f.PctPerDay), Code: "hw.diskforecast.warn", Args: map[string]any{"d": fmt.Sprintf("%.0f", d), "pct": fmt.Sprintf("%.2f", f.PctPerDay)}})
		}
	}
	return out
}
