package hardware

import (
	"encoding/json"
	"errors"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Peringatan "swap tertinggal": swap terpakai banyak padahal RAM longgar, bertahan lama. Bukan tanda bahaya
// (sisa swap saat RAM longgar tidak memperlambat), tetapi memberi tahu proses mana yang memegangnya, supaya
// pemilik bisa memulai ulang layanan itu pada waktu yang tepat. Ambang tetap (bukan pengaturan pemilik).
const (
	SwapHoldMB       = 1024.0           // swap terpakai di atas ini
	SwapHoldPressMax = 50.0             // tekanan memori di bawah ini = RAM bebas > 50%
	SwapHoldFor      = 30 * time.Minute // harus bertahan selama ini
	swapHolderTTL    = 5 * time.Minute  // pemegang terbesar dibaca ulang paling cepat tiap ini
	SwapHoldLink     = "#/sistem/memori/swap"
)

// SwapHolder: pemegang memori terkompresi/swap terbesar menurut `lab mem swap`.
type SwapHolder struct {
	Name  string  `json:"name"`
	Label string  `json:"label"`
	Kind  string  `json:"kind"`
	MB    float64 `json:"cmprs_mb"`
}

// Display: nama yang dibaca manusia (label layanan bila ada).
func (h SwapHolder) Display() string {
	if h.Label != "" {
		return h.Label
	}
	return h.Name
}

// SwapHold: sejak kapan kondisi swap-tertinggal berlangsung tanpa putus (nol = tidak sedang terjadi).
type SwapHold struct {
	Since  time.Time
	Holder *SwapHolder
}

// holding: kondisi satu sampel. Data yang tidak terbaca = tidak (bukan tebakan).
func holding(m *Mem) bool {
	return m != nil && m.SwapUsedMB != nil && m.PressurePct != nil && *m.SwapUsedMB > SwapHoldMB && *m.PressurePct < SwapHoldPressMax
}

// trackHold memperbarui awal kondisi dari sampel baru. Celah sampel lebih dari StaleAfter memutus hitungan,
// karena panel tidak tahu apa yang terjadi selama celah itu. Dipanggil dengan x.mu terkunci.
func (x *state) trackHold(prev *Snapshot, s *Snapshot, now time.Time) {
	gap := prev != nil && now.Unix()-prev.At > int64(StaleAfter.Seconds())
	switch {
	case !holding(s.Mem):
		x.holdSince, x.holder, x.holderAt = time.Time{}, nil, time.Time{}
	case x.holdSince.IsZero() || gap:
		x.holdSince, x.holder, x.holderAt = now, nil, time.Time{}
	}
}

// needHolder: kondisi sudah cukup lama dan pemegang belum dibaca atau sudah basi. Dipanggil dengan x.mu terkunci.
func (x *state) needHolder(now time.Time) bool {
	return !x.holdSince.IsZero() && now.Sub(x.holdSince) >= SwapHoldFor && (x.holderAt.IsZero() || now.Sub(x.holderAt) >= swapHolderTTL)
}

// SetHolderFetch mengganti sumber pemegang swap (tes). Nil mengembalikan ke `lab mem swap`.
func SetHolderFetch(a *core.App, f func() (SwapHolder, error)) {
	x := st(a)
	x.mu.Lock()
	x.holderFn = f
	x.mu.Unlock()
}

func holderLab(a *core.App) (SwapHolder, error) {
	res := a.RunLabTimeout([]string{"mem", "swap"}, "", 20*time.Second)
	if res.Code != 0 || res.TimedOut {
		return SwapHolder{}, errors.New("lab mem swap gagal")
	}
	var out struct {
		Holders []SwapHolder `json:"holders"`
	}
	if err := json.Unmarshal([]byte(res.Out), &out); err != nil {
		return SwapHolder{}, errors.New("keluaran lab mem swap bukan JSON")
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

// refreshHolder membaca pemegang terbesar bila perlu. Proses luar dijalankan tanpa memegang kunci.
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
	if !x.holdSince.Equal(since) { // kondisi berubah selama membaca: buang hasilnya
		return
	}
	x.holderAt = now
	if err == nil {
		x.holder = &h
	}
}

// CurrentHold: salinan status swap-tertinggal untuk Findings.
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
