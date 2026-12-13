package store

import (
	"database/sql"
	"math"
)

const hwSchema = `
CREATE TABLE IF NOT EXISTS hw(t INTEGER PRIMARY KEY, cpu REAL, gpu REAL, ssd REAL, memt REAL, ambient REAL,
  fan REAL, power REAL, press REAL, swap REAL, src TEXT NOT NULL DEFAULT '', throttled INTEGER NOT NULL DEFAULT 0);
`

// HWMigrations menambah kolom beban dan aktivitas disk ke tabel lama (galat "duplicate column" diabaikan pemanggil).
var HWMigrations = []string{
	"ALTER TABLE hw ADD COLUMN gpu_use REAL",
	"ALTER TABLE hw ADD COLUMN ecpu REAL",
	"ALTER TABLE hw ADD COLUMN pcpu REAL",
	"ALTER TABLE hw ADD COLUMN disk_r REAL",
	"ALTER TABLE hw ADD COLUMN disk_w REAL",
	"ALTER TABLE hw ADD COLUMN pow_cpu REAL",
	"ALTER TABLE hw ADD COLUMN pow_gpu REAL",
	"ALTER TABLE hw ADD COLUMN pow_ane REAL",
	"ALTER TABLE hw ADD COLUMN pow_ram REAL",
}

// HWPoint: satu sampel perangkat keras. Nilai nil = tidak terbaca (disimpan NULL, bukan 0, supaya grafik tidak berbohong).
type HWPoint struct {
	CPU, GPU, SSD, Mem, Ambient *float64 // suhu, °C
	Fan                         *float64 // rpm
	Power                       *float64 // watt, daya sistem
	Press                       *float64 // tekanan memori, %
	Swap                        *float64 // swap terpakai, MB
	GPUUse, ECPU, PCPU          *float64 // beban GPU dan kelompok inti hemat/kencang, %
	DiskR, DiskW                *float64 // baca/tulis semua disk, byte per detik
	PowCPU, PowGPU, PowANE      *float64 // daya per komponen chip, watt
	PowRAM                      *float64 // daya memori, watt
	Src                         string
	Throttled                   bool
}

func (s *Store) AddHW(t int64, p HWPoint) {
	th := 0
	if p.Throttled {
		th = 1
	}
	_, _ = s.DB.Exec("INSERT OR REPLACE INTO hw(t,cpu,gpu,ssd,memt,ambient,fan,power,press,swap,src,throttled,gpu_use,ecpu,pcpu,disk_r,disk_w,pow_cpu,pow_gpu,pow_ane,pow_ram) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
		t, nf(p.CPU), nf(p.GPU), nf(p.SSD), nf(p.Mem), nf(p.Ambient), nf(p.Fan), nf(p.Power), nf(p.Press), nf(p.Swap), p.Src, th,
		nf(p.GPUUse), nf(p.ECPU), nf(p.PCPU), nf(p.DiskR), nf(p.DiskW), nf(p.PowCPU), nf(p.PowGPU), nf(p.PowANE), nf(p.PowRAM))
}

func nf(p *float64) any {
	if p == nil {
		return nil
	}
	return *p
}

// HWSeries: rata-rata per ember waktu untuk tiap metrik, puncak sepanjang rentang, dan jumlah sampel (termasuk yang dibatasi macOS).
type HWSeries struct {
	Series           map[string][][2]float64 `json:"series"`
	Peak             map[string]float64      `json:"peak"`
	Samples          int                     `json:"samples"`
	ThrottledSamples int                     `json:"throttled_samples"`
}

var hwCols = []struct{ key, col string }{
	{"cpu", "cpu"}, {"gpu", "gpu"}, {"ssd", "ssd"}, {"memory", "memt"}, {"ambient", "ambient"},
	{"fan", "fan"}, {"power", "power"}, {"pressure", "press"}, {"swap", "swap"},
	{"gpu_use", "gpu_use"}, {"ecpu", "ecpu"}, {"pcpu", "pcpu"}, {"disk_read", "disk_r"}, {"disk_write", "disk_w"},
	{"pow_cpu", "pow_cpu"}, {"pow_gpu", "pow_gpu"}, {"pow_ane", "pow_ane"}, {"pow_ram", "pow_ram"},
}

func (s *Store) HWSeries(since, bucket int64) HWSeries {
	out := HWSeries{Series: map[string][][2]float64{}, Peak: map[string]float64{}}
	for _, c := range hwCols {
		out.Series[c.key] = [][2]float64{}
		rows, err := s.DB.Query("SELECT (t/?)*? AS b, AVG("+c.col+") FROM hw WHERE t>=? AND "+c.col+" IS NOT NULL GROUP BY b ORDER BY b", bucket, bucket, since)
		if err != nil {
			continue
		}
		for rows.Next() {
			var b int64
			var v sql.NullFloat64
			if rows.Scan(&b, &v) == nil && v.Valid {
				out.Series[c.key] = append(out.Series[c.key], [2]float64{float64(b), roundFor(c.key, v.Float64)})
			}
		}
		_ = rows.Close()
		var mx sql.NullFloat64
		if s.DB.QueryRow("SELECT MAX("+c.col+") FROM hw WHERE t>=?", since).Scan(&mx) == nil && mx.Valid {
			out.Peak[c.key] = roundFor(c.key, mx.Float64)
		}
	}
	_ = s.DB.QueryRow("SELECT COUNT(*), COALESCE(SUM(throttled),0) FROM hw WHERE t>=?", since).Scan(&out.Samples, &out.ThrottledSamples)
	return out
}

func (s *Store) PruneHW(before int64) {
	_, _ = s.DB.Exec("DELETE FROM hw WHERE t<?", before)
}

// roundFor: daya komponen sering di bawah 1 W, jadi dibulatkan 2 desimal; metrik lain 1 desimal.
func roundFor(key string, v float64) float64 {
	if len(key) > 4 && key[:4] == "pow_" {
		return math.Round(v*100) / 100
	}
	return math.Round(v*10) / 10
}
