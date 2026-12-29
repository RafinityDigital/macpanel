package system

import (
	"bytes"
	"context"
	"net/http"
	"os"
	"os/exec"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

const (
	sampleEvery   = 30 * time.Second
	retainSeconds = 7 * 24 * 3600
)

type Runner func(timeout time.Duration, name string, args ...string) (string, error)

func realRun(timeout time.Duration, name string, args ...string) (string, error) {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, name, args...)
	cmd.Env = []string{"PATH=/usr/bin:/bin:/usr/sbin:/sbin", "LANG=C", "LC_ALL=C"}
	var out bytes.Buffer
	cmd.Stdout = &out
	err := cmd.Run()
	return out.String(), err
}

var topIdleRE = regexp.MustCompile(`([0-9]+(?:\.[0-9]+)?)% idle`)

var vmPageRE = regexp.MustCompile(`page size of (\d+) bytes`)

var loadRE = regexp.MustCompile(`\{\s*([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s*\}`)

var bootRE = regexp.MustCompile(`sec\s*=\s*(\d+)`)

var ipv4RE = regexp.MustCompile(`^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$`)

var ifaceNameR = regexp.MustCompile(`^[a-z]+[0-9]+\*?$`)

// parseTop takes the LAST sample (the first sample of top reflects the time since boot, not the current moment).
func parseTop(out string) (float64, bool) {
	cpu, ok := 0.0, false
	for _, ln := range strings.Split(out, "\n") {
		if !strings.Contains(ln, "CPU usage:") {
			continue
		}
		if m := topIdleRE.FindStringSubmatch(ln); m != nil {
			idle, _ := strconv.ParseFloat(m[1], 64)
			if idle >= 0 && idle <= 100 {
				cpu, ok = 100-idle, true
			}
		}
	}
	return cpu, ok
}

// parseVMStat computes "Memory Used" the way Activity Monitor does: App Memory (anonymous pages minus purgeable) + Wired + Compressed, divided by physical
// memory. The file cache does NOT count as used, same as in Activity Monitor.
func parseVMStat(out string, total uint64) (float64, bool) {
	if total == 0 {
		return 0, false
	}
	ps := vmPageRE.FindStringSubmatch(out)
	if ps == nil {
		return 0, false
	}
	page, _ := strconv.ParseUint(ps[1], 10, 64)
	get := func(label string) (uint64, bool) {
		m := regexp.MustCompile(`(?m)^` + regexp.QuoteMeta(label) + `:\s*(\d+)\.`).FindStringSubmatch(out)
		if m == nil {
			return 0, false
		}
		v, _ := strconv.ParseUint(m[1], 10, 64)
		return v, true
	}
	anon, ok1 := get("Anonymous pages")
	purg, ok2 := get("Pages purgeable")
	wired, ok3 := get("Pages wired down")
	comp, ok4 := get("Pages occupied by compressor")
	if !ok1 || !ok2 || !ok3 || !ok4 || page == 0 {
		return 0, false
	}
	if purg > anon {
		purg = anon
	}
	pct := float64((anon-purg+wired+comp)*page) / float64(total) * 100
	if pct < 0 || pct > 100 {
		return 0, false
	}
	return pct, true
}

func parseLoad(out string) ([3]float64, bool) {
	m := loadRE.FindStringSubmatch(out)
	if m == nil {
		return [3]float64{}, false
	}
	var l [3]float64
	for i := 0; i < 3; i++ {
		l[i], _ = strconv.ParseFloat(m[i+1], 64)
	}
	return l, true
}

func parseBoot(out string) (int64, bool) {
	m := bootRE.FindStringSubmatch(out)
	if m == nil {
		return 0, false
	}
	v, _ := strconv.ParseInt(m[1], 10, 64)
	return v, v > 0
}

type netCounter struct {
	RX, TX uint64
	IP     string
}

// ParseNetstat reads `netstat -ibn`. Columns are counted from the RIGHT because the Address column is empty on utun*. Only non-loopback interfaces with IPv4
// are reported (LAN and Tailscale), not dozens of sleeping interfaces.
func ParseNetstat(out string) map[string]netCounter {
	cnt := map[string]netCounter{}
	ips := map[string]string{}
	for _, ln := range strings.Split(out, "\n") {
		f := strings.Fields(ln)
		if len(f) < 10 || !ifaceNameR.MatchString(f[0]) {
			continue
		}
		name := strings.TrimSuffix(f[0], "*")
		if strings.HasPrefix(f[2], "<Link#") {
			n := len(f)
			rx, e1 := strconv.ParseUint(f[n-5], 10, 64)
			tx, e2 := strconv.ParseUint(f[n-2], 10, 64)
			if e1 == nil && e2 == nil {
				cnt[name] = netCounter{RX: rx, TX: tx}
			}
		} else if ipv4RE.MatchString(f[3]) {
			ips[name] = f[3]
		}
	}
	res := map[string]netCounter{}
	for name, ip := range ips {
		if c, ok := cnt[name]; ok && !strings.HasPrefix(ip, "127.") {
			c.IP = ip
			res[name] = c
		}
	}
	return res
}

func IfaceLabel(name, ip string) string {
	if strings.HasPrefix(ip, "100.") {
		return "Tailscale (" + name + ")"
	}
	return "LAN (" + name + ")"
}

type ProcInfo struct {
	Name  string  `json:"name"`
	CPU   float64 `json:"cpu"`
	RSSMB float64 `json:"rss_mb"`
}

// topBy takes the n processes with the largest value by key (stable order for equal values).
func topBy(all []ProcInfo, n int, key func(ProcInfo) float64) []ProcInfo {
	c := append([]ProcInfo(nil), all...)
	sort.SliceStable(c, func(i, j int) bool { return key(c[i]) > key(c[j]) })
	if len(c) > n {
		c = c[:n]
	}
	return c
}

// parsePS reads `ps -Aco pid,pcpu,rss,comm -r` (comm only: process arguments can contain secrets and are not shown).
func parsePS(out string, n int) []ProcInfo {
	res := []ProcInfo{}
	for i, ln := range strings.Split(out, "\n") {
		f := strings.Fields(ln)
		if i == 0 || len(f) < 4 {
			continue
		}
		cpu, e1 := strconv.ParseFloat(f[1], 64)
		rss, e2 := strconv.ParseFloat(f[2], 64)
		if e1 != nil || e2 != nil {
			continue
		}
		res = append(res, ProcInfo{Name: strings.Join(f[3:], " "), CPU: cpu, RSSMB: rss / 1024})
		if len(res) >= n {
			break
		}
	}
	return res
}

type Collector struct {
	a        *core.App
	memTotal uint64
	Runner   Runner
	Disk     func() (total, free uint64)
	mu       sync.Mutex
	prev     map[string]netCounter
	prevT    time.Time
	cpuAt    int64 // the last time the values in `last` were really read (0 = never)
	memAt    int64
	last     struct {
		CPU, Mem, Disk float64
		Load           [3]float64
		Nets           map[string]netCounter
	}
}

// purgeableJS reads the "important usage" capacity of the volume (the number System Settings uses). No shell from a string: the script is fixed.
const purgeableJS = `ObjC.import("Foundation");var r=$.NSURL.fileURLWithPath("/").resourceValuesForKeysError($(["NSURLVolumeAvailableCapacityForImportantUsageKey"]),null);String(ObjC.unwrap(r.objectForKey("NSURLVolumeAvailableCapacityForImportantUsageKey")))`

// parsePurgeable: the difference between the "important usage" capacity and the real free space; 0 when it makes no sense.
func parsePurgeable(out string, free uint64) uint64 {
	v, err := strconv.ParseUint(strings.TrimSpace(out), 10, 64)
	if err != nil || v <= free {
		return 0
	}
	return v - free
}

func NewCollector(a *core.App) *Collector {
	return &Collector{a: a, Runner: realRun, Disk: diskUsage}
}

// DataMount: the internal data volume of macOS (the one measured as the main "Disk").
const DataMount = "/System/Volumes/Data"

func diskUsage() (uint64, uint64) {
	var st syscall.Statfs_t
	if err := syscall.Statfs(DataMount, &st); err != nil {
		if err := syscall.Statfs("/", &st); err != nil {
			return 0, 0
		}
	}
	return st.Blocks * uint64(st.Bsize), st.Bavail * uint64(st.Bsize)
}

// Sample takes one sample and stores it. A value that could not be read is NOT made up: the sample is skipped when both CPU and memory failed.
func (c *Collector) Sample(now time.Time) {
	t := now.Unix()
	cpu, cpuOK := 0.0, false
	if o, err := c.Runner(10*time.Second, "/usr/bin/top", "-l", "2", "-n", "0", "-s", "1"); err == nil {
		cpu, cpuOK = parseTop(o)
	}
	mem, memOK := 0.0, false
	if c.memTotal == 0 {
		if o, err := c.Runner(3*time.Second, "/usr/sbin/sysctl", "-n", "hw.memsize"); err == nil {
			c.memTotal, _ = strconv.ParseUint(strings.TrimSpace(o), 10, 64)
		}
	}
	if o, err := c.Runner(5*time.Second, "/usr/bin/vm_stat"); err == nil {
		mem, memOK = parseVMStat(o, c.memTotal)
	}
	var load [3]float64
	if o, err := c.Runner(3*time.Second, "/usr/sbin/sysctl", "-n", "vm.loadavg"); err == nil {
		load, _ = parseLoad(o)
	}
	total, free := c.Disk()
	diskPct := 0.0
	if total > 0 {
		diskPct = float64(total-free) / float64(total) * 100
	}
	if cpuOK || memOK {
		c.a.Store.AddSample(t, cpu, mem, diskPct, load[0], cpuOK, memOK)
	}
	nets := map[string]netCounter{}
	if o, err := c.Runner(5*time.Second, "/usr/sbin/netstat", "-ibn"); err == nil {
		nets = ParseNetstat(o)
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.prev != nil && now.After(c.prevT) {
		dt := now.Sub(c.prevT).Seconds()
		for name, cur := range nets {
			p, ok := c.prev[name]
			if !ok || cur.RX < p.RX || cur.TX < p.TX { // new interface or counter reset: no rate
				continue
			}
			c.a.Store.AddNet(t, name, IfaceLabel(name, cur.IP), float64(cur.RX-p.RX)/dt, float64(cur.TX-p.TX)/dt, int64(cur.RX-p.RX), int64(cur.TX-p.TX))
		}
	}
	c.prev, c.prevT = nets, now
	c.last.Disk, c.last.Load, c.last.Nets = diskPct, load, nets
	if cpuOK { // a failed read uses the last valid value, not zero: `top` exceeds its time limit exactly when the Mac is busy
		c.last.CPU, c.cpuAt = cpu, t
	}
	if memOK {
		c.last.Mem, c.memAt = mem, t
	}
}

// sampleTTL: CPU and memory values older than this are shown as unknown.
const sampleTTL = 10 * sampleEvery

// sampleAt: when the CPU and memory values were last read (the older of the two); 0 = none yet or too long ago. c.mu is locked.
func (c *Collector) sampleAt(now time.Time) int64 {
	at := min(c.cpuAt, c.memAt)
	if now.Unix()-at > int64(sampleTTL/time.Second) {
		return 0
	}
	return at
}

// volEvery: the usage of extra disks changes slowly, so it is recorded every 10 samples (5 minutes), not every 30 seconds.
const volEvery = 10

// SampleVolumes records the usage of every extra disk (not of the internal data volume, which is already in metrics.disk).
func SampleVolumes(a *core.App, now time.Time) {
	pts, vols := []store.VolPoint{}, volumesInfo(a)
	if a.Now().Sub(VolumesRead(a)) > volumesTTL {
		return // could not be read: the old list is not a new measurement
	}
	for _, v := range vols {
		if v.Mount == DataMount || v.Total == 0 {
			continue
		}
		pts = append(pts, store.VolPoint{Mount: v.Mount, Name: v.Name, Kind: v.Kind, Total: v.Total, Used: v.Used})
	}
	a.Store.AddVols(now.Unix(), pts)
}

func (c *Collector) Run(ctx context.Context) {
	c.Sample(time.Now())
	SampleVolumes(c.a, time.Now())
	tk := time.NewTicker(sampleEvery)
	defer tk.Stop()
	n := 0
	for {
		select {
		case <-ctx.Done():
			return
		case now := <-tk.C:
			c.Sample(now)
			n++
			if n%volEvery == 0 {
				SampleVolumes(c.a, now)
			}
			if n%120 == 0 {
				c.a.Store.PruneMetrics(now.Unix() - retainSeconds)
				c.a.Store.PruneVols(now.Unix() - retainSeconds)
				pruneHistory(c.a.Store, now)
			}
		}
	}
}

type rangeSpec struct {
	Sec, Bucket int64
}

var ranges = map[string]rangeSpec{"1h": {3600, 30}, "24h": {86400, 300}, "7d": {7 * 86400, 1800}}

func Metrics(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	rk := r.URL.Query().Get("range")
	if rk == "" {
		rk = "24h"
	}
	rs, ok := ranges[rk]
	if !ok {
		core.WriteError(w, 400, "range harus 1h, 24h, atau 7d")
		return
	}
	now := a.Now().Unix()
	cpu, mem, disk, load := a.Store.Series(now-rs.Sec, rs.Bucket)
	core.WriteJSON(w, 200, map[string]any{"now": now, "range": rk, "bucket": rs.Bucket, "interval": int(sampleEvery.Seconds()),
		"cpu": cpu, "mem": mem, "disk": disk, "load": load, "nets": a.Store.NetSeries(now-rs.Sec, rs.Bucket),
		"vols": volSeries(a, now-rs.Sec, rs.Bucket)})
}

type SystemInfo struct {
	Host      string `json:"host"`
	OS        string `json:"os"`
	Cores     int    `json:"cores"`
	MemTotal  uint64 `json:"mem_total"`
	DiskTotal uint64 `json:"disk_total"`
	DiskFree  uint64 `json:"disk_free"`
	// Space that macOS may free by itself (caches, snapshots); "available" in System Settings = DiskFree + DiskPurgeable.
	DiskPurgeable uint64     `json:"disk_purgeable"`
	Volumes       []Volume   `json:"volumes"`
	Boot          int64      `json:"boot"`
	Load          [3]float64 `json:"load"`
	CPU           float64    `json:"cpu"`
	Mem           float64    `json:"mem"`
	MemDetail     *MemDetail `json:"mem_detail"`
	Disk          float64    `json:"disk"`
	SampleAt      int64      `json:"sample_at"`
	Tailnet       string     `json:"tailnet_ip"`
	Nets          []NetNow   `json:"nets"`
	Top           []ProcInfo `json:"top"`
	// TopMem: the largest memory users (RSS) from the same ps output; names are shortened but not merged.
	TopMem []ProcInfo  `json:"top_mem"`
	Backup *BackupInfo `json:"backup"`
	// BackupUnknown: the backup info has not been read yet because its disk is slow to answer (USB HDD waking up/stuck). Not the same as "no backups yet".
	BackupUnknown bool           `json:"backup_unknown,omitempty"`
	Extra         map[string]any `json:"-"`
}

type NetNow struct {
	Iface string  `json:"iface"`
	Label string  `json:"label"`
	IP    string  `json:"ip"`
	RXBps float64 `json:"rx_bps"`
	TXBps float64 `json:"tx_bps"`
}

type BackupInfo struct {
	At    int64  `json:"at"`
	Count int    `json:"count"`
	Local bool   `json:"local_only"`
	Name  string `json:"name"`
	// Auto/EveryDays: the automatic schedule from backup.conf; the threshold for an "old backup" follows the schedule, not a fixed number.
	Auto      bool         `json:"auto"`
	EveryDays int          `json:"every_days"`
	Offsite   *OffsiteInfo `json:"offsite,omitempty"`
	// Loc: disk name of the active backup location ("" = internal disk). LocMissing: that disk is not mounted now; At/Name/Count come from the catalog.
	Loc        string `json:"loc,omitempty"`
	LocMissing bool   `json:"loc_missing,omitempty"`
	// Skipped: names of the database engines left out of the last backup (a partial backup), according to its manifest. Empty = complete.
	Skipped []string `json:"skipped,omitempty"`
	// RegularAt: the last backup that was not made for an update; 0 = there is none.
	RegularAt int64 `json:"regular_at,omitempty"`
}

// TurnAt: the backup that the schedule goes by. One that was made for an update does not take the turn of the schedule (backup.sh), so it does not prove that
// the schedule works either. Without a schedule, or while there is no other backup, any backup counts.
func (b *BackupInfo) TurnAt() int64 {
	if b.Auto && b.RegularAt > 0 {
		return b.RegularAt
	}
	return b.At
}

func backupInfo(a *core.App) *BackupInfo {
	auto, every := backupSchedule(a.Home)
	loc := backupLocation(a.Home)
	root := a.Root + "/backup/staging"
	if loc != "" {
		root = loc + "/macmini-backup"
		if !isMountedDir(loc) {
			// The disk of the location is unplugged: what the catalog remembers (internal disk), not "no backups yet".
			b := catalogNewest(a.Home, loc)
			if b != nil {
				b.Auto, b.EveryDays, b.Loc, b.LocMissing = auto, every, strings.TrimPrefix(loc, "/Volumes/"), true
			}
			return b
		}
	}
	dirs, _ := os.ReadDir(root)
	names := []string{}
	for _, d := range dirs {
		if d.IsDir() && len(d.Name()) == 15 && d.Name()[0] == '2' {
			names = append(names, d.Name())
		}
	}
	if len(names) == 0 {
		return nil
	}
	sort.Strings(names)
	last := names[len(names)-1]
	st, err := os.Stat(root + "/" + last)
	if err != nil {
		return nil
	}
	b := &BackupInfo{At: st.ModTime().Unix(), Count: len(names), Local: loc == "", Name: last, Auto: auto, EveryDays: every, Offsite: offsiteInfo(a.Home, a.Now().Unix()), Loc: strings.TrimPrefix(loc, "/Volumes/")}
	for _, n := range slices.Backward(names) {
		skipped, update := readManifest(root + "/" + n)
		if n == last {
			b.Skipped = skipped
		}
		if !update {
			if st, err := os.Stat(root + "/" + n); err == nil {
				b.RegularAt = st.ModTime().Unix()
			}
			break
		}
	}
	return b
}

func systemInfo(a *core.App) SystemInfo {
	c := ActiveCollector(a)
	si := SystemInfo{Cores: 0, OS: "macOS"}
	si.Host, _ = os.Hostname()
	si.Host = strings.TrimSuffix(si.Host, ".local")
	run := realRun
	if c != nil {
		run = c.Runner
	}
	if o, err := run(3*time.Second, "/usr/sbin/sysctl", "-n", "hw.ncpu"); err == nil {
		si.Cores, _ = strconv.Atoi(strings.TrimSpace(o))
	}
	if o, err := run(3*time.Second, "/usr/sbin/sysctl", "-n", "hw.memsize"); err == nil {
		si.MemTotal, _ = strconv.ParseUint(strings.TrimSpace(o), 10, 64)
	}
	if o, err := run(3*time.Second, "/usr/sbin/sysctl", "-n", "kern.boottime"); err == nil {
		si.Boot, _ = parseBoot(o)
	}
	if o, err := run(3*time.Second, "/usr/bin/sw_vers", "-productVersion"); err == nil {
		si.OS = "macOS " + strings.TrimSpace(o)
	}
	if o, err := run(4*time.Second, "/bin/ps", "-Aco", "pid,pcpu,rss,comm", "-r"); err == nil {
		all := parsePS(o, 100000)
		si.Top = topBy(all, 8, func(p ProcInfo) float64 { return p.CPU })
		si.TopMem = topBy(all, 5, func(p ProcInfo) float64 { return p.RSSMB })
	}
	si.MemDetail = memDetail(run)
	if c != nil {
		si.DiskTotal, si.DiskFree = c.Disk()
		if o, err := run(5*time.Second, "/usr/bin/osascript", "-l", "JavaScript", "-e", purgeableJS); err == nil {
			si.DiskPurgeable = parsePurgeable(o, si.DiskFree)
		}
		c.mu.Lock()
		si.CPU, si.Mem, si.Disk, si.Load, si.SampleAt = c.last.CPU, c.last.Mem, c.last.Disk, c.last.Load, c.sampleAt(a.Now())
		cur := c.last.Nets
		c.mu.Unlock()
		names := make([]string, 0, len(cur))
		for n := range cur {
			names = append(names, n)
		}
		sort.Strings(names)
		for _, n := range names {
			rx, tx := a.Store.LastRate(n)
			si.Nets = append(si.Nets, NetNow{Iface: n, Label: IfaceLabel(n, cur[n].IP), IP: cur[n].IP, RXBps: rx, TXBps: tx})
			if strings.HasPrefix(cur[n].IP, "100.") {
				si.Tailnet = cur[n].IP
			}
		}
	}
	si.Backup, si.BackupUnknown = backupInfoTimed(a, BackupReadWait)
	si.Volumes = volumesInfo(a)
	return si
}

// BackupReadWait: how long to wait for the backup info. The backup location can be on a USB disk that is asleep or stuck; the system summary and the alerts
// (held by the same lock) must not wait along with it.
var BackupReadWait = 3 * time.Second

type bkHolder struct {
	mu      sync.Mutex
	last    *BackupInfo
	has     bool
	running bool
}

// backupInfoTimed: read the backup info in a separate goroutine. After the limit, return the last known result; if it was never read, unknown=true (not nil,
// which means "no backups yet"). A late read still saves its result for the next call, and only one read runs at a time.
func backupInfoTimed(a *core.App, wait time.Duration) (*BackupInfo, bool) {
	h := core.Local[bkHolder](a, "backup-info")
	h.mu.Lock()
	if h.running {
		v, has := h.last, h.has
		h.mu.Unlock()
		return v, !has
	}
	h.running = true
	h.mu.Unlock()
	ch := make(chan *BackupInfo, 1)
	go func() {
		v := backupInfo(a)
		h.mu.Lock()
		h.last, h.has, h.running = v, true, false
		h.mu.Unlock()
		ch <- v
	}()
	select {
	case v := <-ch:
		return v, false
	case <-time.After(wait):
		h.mu.Lock()
		v, has := h.last, h.has
		h.mu.Unlock()
		return v, !has
	}
}

// CachedSystemInfo: the system summary with a cache of 8 seconds; used by GET /api/system and the alerts.
func CachedSystemInfo(a *core.App) SystemInfo {
	st := core.Local[sysState](a, "system")
	st.mu.Lock()
	defer st.mu.Unlock()
	if st.cache == nil || a.Now().Sub(st.at) > 8*time.Second {
		si := systemInfo(a)
		st.cache, st.at = &si, a.Now()
	}
	return *st.cache
}

func System(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.WriteJSON(w, 200, CachedSystemInfo(a))
}

// sysState: cache ringkasan sistem (domain system).
type sysState struct {
	mu    sync.Mutex
	cache *SystemInfo
	at    time.Time
}

// colHolder: the metrics collector that is running (empty in tests).
type colHolder struct{ c *Collector }

func SetCollector(a *core.App, c *Collector) { core.Local[colHolder](a, "collector").c = c }

func ActiveCollector(a *core.App) *Collector { return core.Local[colHolder](a, "collector").c }

// VolHistory: the history of one extra disk plus whether it is mounted now.
type VolHistory struct {
	store.VolSeries
	Mounted bool `json:"mounted"`
}

// volSeries combines the stored history with the list of disks mounted now: a disk that was just connected and has no samples yet still appears (without
// points), and an unplugged disk stays visible until its history runs out.
func volSeries(a *core.App, since, bucket int64) []VolHistory {
	out := []VolHistory{}
	seen := map[string]int{}
	for _, v := range a.Store.VolSeriesAll(since, bucket) {
		seen[v.Mount] = len(out)
		out = append(out, VolHistory{VolSeries: v})
	}
	for _, v := range volumesInfo(a) {
		if v.Mount == DataMount || v.Total == 0 {
			continue
		}
		if i, ok := seen[v.Mount]; ok {
			out[i].Mounted, out[i].Name, out[i].Kind, out[i].Total, out[i].Used = true, v.Name, v.Kind, v.Total, v.Used
			continue
		}
		out = append(out, VolHistory{VolSeries: store.VolSeries{Mount: v.Mount, Name: v.Name, Kind: v.Kind, Points: [][2]float64{}, Total: v.Total, Used: v.Used}, Mounted: true})
	}
	return out
}
