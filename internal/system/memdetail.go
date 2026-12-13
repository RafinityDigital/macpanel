package system

import (
	"regexp"
	"strconv"
	"strings"
	"time"
)

// MemDetail memecah pemakaian memori seperti Activity Monitor. Nilai dalam byte; nil = tidak terbaca (tidak dikarang).
// App + Wired + Compressed = "terpakai" (sama dengan si.Mem). Cached = berkas yang disimpan sementara dan bisa dilepas kapan saja.
type MemDetail struct {
	App        *uint64 `json:"app"`
	Wired      *uint64 `json:"wired"`
	Compressed *uint64 `json:"compressed"`
	Cached     *uint64 `json:"cached"`
	SwapUsed   *uint64 `json:"swap_used"`
	SwapTotal  *uint64 `json:"swap_total"`
	// Pressure: "normal", "warn", atau "critical" dari kern.memorystatus_vm_pressure_level; "" = tidak terbaca.
	Pressure string `json:"pressure"`
}

func vmPages(out string) (map[string]uint64, uint64) {
	ps := vmPageRE.FindStringSubmatch(out)
	if ps == nil {
		return nil, 0
	}
	page, _ := strconv.ParseUint(ps[1], 10, 64)
	m := map[string]uint64{}
	for _, l := range strings.Split(out, "\n") {
		k, v, ok := strings.Cut(l, ":")
		if !ok {
			continue
		}
		n, err := strconv.ParseUint(strings.TrimSuffix(strings.TrimSpace(v), "."), 10, 64)
		if err == nil {
			m[strings.Trim(strings.TrimSpace(k), `"`)] = n
		}
	}
	return m, page
}

func parseMemDetail(vm string, d *MemDetail) {
	m, page := vmPages(vm)
	if page == 0 {
		return
	}
	b := func(v uint64) *uint64 { x := v * page; return &x }
	anon, ok1 := m["Anonymous pages"]
	purg, ok2 := m["Pages purgeable"]
	if ok1 && ok2 {
		if purg > anon {
			purg = anon
		}
		d.App = b(anon - purg)
	}
	if v, ok := m["Pages wired down"]; ok {
		d.Wired = b(v)
	}
	if v, ok := m["Pages occupied by compressor"]; ok {
		d.Compressed = b(v)
	}
	if fb, ok := m["File-backed pages"]; ok && ok2 {
		d.Cached = b(fb + purg)
	}
}

var swapRE = regexp.MustCompile(`total = ([\d.]+)M\s+used = ([\d.]+)M`)

func parseSwap(out string, d *MemDetail) {
	s := swapRE.FindStringSubmatch(out)
	if s == nil {
		return
	}
	tot, e1 := strconv.ParseFloat(s[1], 64)
	used, e2 := strconv.ParseFloat(s[2], 64)
	if e1 != nil || e2 != nil || used > tot || tot > 1e7 {
		return
	}
	t, u := uint64(tot*1024*1024), uint64(used*1024*1024)
	d.SwapTotal, d.SwapUsed = &t, &u
}

func parsePressure(out string) string {
	switch strings.TrimSpace(out) {
	case "1":
		return "normal"
	case "2":
		return "warn"
	case "4":
		return "critical"
	}
	return ""
}

func memDetail(run Runner) *MemDetail {
	d := &MemDetail{}
	if o, err := run(5*time.Second, "/usr/bin/vm_stat"); err == nil {
		parseMemDetail(o, d)
	}
	if o, err := run(3*time.Second, "/usr/sbin/sysctl", "-n", "vm.swapusage"); err == nil {
		parseSwap(o, d)
	}
	if o, err := run(3*time.Second, "/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"); err == nil {
		d.Pressure = parsePressure(o)
	}
	return d
}
