package system

import (
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// Volume: satu disk/volume terpasang, bentuk sama dengan keluaran `lab sys volumes` (satu sumber untuk kartu Disk terpasang,
// Ringkasan, dan Pantau supaya angkanya selalu sinkron).
type Volume struct {
	Name      string `json:"name"`
	Mount     string `json:"mount"`
	Device    string `json:"device"`
	FS        string `json:"fs"`
	Kind      string `json:"kind"` // internal | external | network | image
	Bus       string `json:"bus"`
	SSD       *bool  `json:"ssd"`
	Removable bool   `json:"removable"`
	ReadOnly  bool   `json:"readonly"`
	Smart     string `json:"smart"` // Verified | Failing | Not Supported | "" (tidak diketahui)
	Total     uint64 `json:"total"`
	Free      uint64 `json:"free"`
	Used      uint64 `json:"used"`
}

const volumesTTL = 60 * time.Second

// volCache menyimpan hasil terakhir; gagal membaca tidak menghapus hasil lama (disk tidak mendadak "hilang" dari layar).
type volCache struct {
	mu   sync.Mutex
	at   time.Time
	ok   time.Time // kapan daftar ini benar-benar terbaca
	vols []Volume
}

// get mengembalikan hasil cache bila masih segar; bila tidak, memanggil fetch. fetch yang gagal mempertahankan hasil lama.
func (c *volCache) get(now time.Time, fetch func() ([]Volume, bool)) []Volume {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.vols != nil && now.Sub(c.at) < volumesTTL {
		return c.vols
	}
	if v, ok := fetch(); ok {
		c.vols, c.at, c.ok = v, now, now
	} else if c.vols != nil {
		c.at = now.Add(-volumesTTL + 10*time.Second) // coba lagi 10 detik lagi, bukan tiap permintaan
	}
	return c.vols
}

func fetchVolumes(a *core.App) ([]Volume, bool) {
	res := a.RunLabTimeout([]string{"sys", "volumes"}, "", 20*time.Second)
	var out struct {
		Volumes []Volume `json:"volumes"`
	}
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &out) {
		return nil, false
	}
	if out.Volumes == nil {
		out.Volumes = []Volume{}
	}
	for i := range out.Volumes { // nilai dari luar dibatasi ke daftar tertutup
		switch out.Volumes[i].Smart {
		case "Verified", "Failing", "Not Supported":
		default:
			out.Volumes[i].Smart = ""
		}
	}
	return out.Volumes, true
}

// reset membuat permintaan berikutnya membaca ulang (mis. setelah disk dipasang atau dilepas dari panel).
func (c *volCache) reset() {
	c.mu.Lock()
	c.at = time.Time{} // hasil lama tetap disimpan: bila pembacaan ulang gagal, layar tidak kosong
	c.mu.Unlock()
}

// peek: hasil terakhir tanpa membaca ulang.
func (c *volCache) peek() []Volume {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.vols
}

func (c *volCache) read() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.ok
}

type volHolder struct{ c volCache }

// VolumesRead: kapan daftar disk terakhir benar-benar terbaca (nol = belum pernah sejak panel dimulai).
func VolumesRead(a *core.App) time.Time { return core.Local[volHolder](a, "volumes").c.read() }

func forgetVolumes(a *core.App) { core.Local[volHolder](a, "volumes").c.reset() }

func volumesInfo(a *core.App) []Volume {
	return core.Local[volHolder](a, "volumes").c.get(a.Now(), func() ([]Volume, bool) { return fetchVolumes(a) })
}
