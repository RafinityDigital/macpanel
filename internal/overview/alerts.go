package overview

import (
	"context"
	"fmt"
	"net/http"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/auth"
	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/exposure"
	"github.com/RafinityDigital/macpanel/internal/hardware"
	"github.com/RafinityDigital/macpanel/internal/netmon"
	"github.com/RafinityDigital/macpanel/internal/services"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/system"
	"github.com/RafinityDigital/macpanel/internal/updates"
	"github.com/RafinityDigital/macpanel/internal/warp"
)

type Alert struct {
	ID     string `json:"id"`
	Level  string `json:"level"` // bad | warn
	Title  string `json:"title"`
	Detail string `json:"detail"`
	Link   string `json:"link"`
	// Code + Args: kunci terjemahan stabil untuk UI (Title/Detail tetap berbahasa Indonesia sebagai cadangan dan untuk notifikasi).
	Code string         `json:"code,omitempty"`
	Args map[string]any `json:"args,omitempty"`
	// Local: hanya tampil di panel, tidak dikirim sebagai pesan (pengirimnya punya jalur sendiri).
	Local bool `json:"-"`
}

func coded(a Alert, code string, args map[string]any) Alert {
	a.Code, a.Args = code, args
	return a
}

// Ambang disk tambahan: lebih longgar dari disk utama (85/92), karena disk penyimpanan wajar terisi tinggi.
const (
	VolWarnPct = 90.0
	VolBadPct  = 95.0
)

// ComputeAlerts murni (tanpa I/O) agar mudah diuji. Semua ambang ada di sini.
// AlertOpt menambah konteks opsional ke ComputeAlerts tanpa mengubah pemanggil yang sudah ada.
type AlertOpt func(*alertCtx)

type alertCtx struct {
	dockerOwners map[string]string
	recentVols   []SeenVolume
}

// SeenVolume: disk tambahan yang punya sampel pemakaian baru-baru ini (LastT = waktu sampel terakhirnya).
type SeenVolume struct {
	Mount, Name string
	LastT       int64
}

// VolGoneWindow: berapa lama disk yang menghilang diperingatkan. Panel tidak bisa membedakan disk yang sengaja
// di-eject dari yang putus sendiri, jadi peringatannya sementara dan hilang sendiri.
const VolGoneWindow = time.Hour

// WithRecentVolumes memberi daftar disk yang baru-baru ini terukur, supaya disk yang menghilang bisa diperingatkan.
func WithRecentVolumes(vs []SeenVolume) AlertOpt {
	return func(c *alertCtx) { c.recentVols = vs }
}

// WithDockerDeps memberi tahu pemeriksa situs proyek Docker mana yang menerbitkan port loopback mana (port -> proyek),
// sehingga situs yang mati karena Docker berhenti tidak ditandai sebagai kerusakan.
func WithDockerDeps(owners map[string]string) AlertOpt {
	return func(c *alertCtx) { c.dockerOwners = owners }
}

func ComputeAlerts(si *system.SystemInfo, svcs []services.ServiceInfo, sites []sites.SiteRow, now time.Time, probed bool, opts ...AlertOpt) []Alert {
	var ctx alertCtx
	for _, o := range opts {
		o(&ctx)
	}
	dockerDown := false
	for _, s := range svcs {
		if s.ID == "docker" && s.Installed && s.State != "running" {
			dockerDown = true
		}
	}
	out := []Alert{}
	if si != nil && si.DiskTotal > 0 {
		used := 100 * (1 - float64(si.DiskFree)/float64(si.DiskTotal))
		switch {
		case used >= 92:
			out = append(out, coded(Alert{ID: "disk", Level: "bad", Title: "Disk hampir penuh", Detail: fmt.Sprintf("%.0f%% terpakai, sisa %.1f GB", used, float64(si.DiskFree)/1e9), Link: "#/pantau"}, "disk.bad", map[string]any{"used": fmt.Sprintf("%.0f", used), "free": fmt.Sprintf("%.1f", float64(si.DiskFree)/1e9)}))
		case used >= 85:
			out = append(out, coded(Alert{ID: "disk", Level: "warn", Title: "Disk mulai penuh", Detail: fmt.Sprintf("%.0f%% terpakai, sisa %.1f GB", used, float64(si.DiskFree)/1e9), Link: "#/pantau"}, "disk.warn", map[string]any{"used": fmt.Sprintf("%.0f", used), "free": fmt.Sprintf("%.1f", float64(si.DiskFree)/1e9)}))
		}
	}
	if si != nil {
		for _, v := range si.Volumes {
			if v.Smart == "Failing" { // berlaku untuk semua disk, termasuk disk utama
				out = append(out, coded(Alert{ID: "smart-" + v.Mount, Level: "bad", Title: "Disk " + v.Name + " melaporkan kerusakan (SMART)", Detail: "Salin data penting dari disk ini sekarang; disk bisa mati kapan saja", Link: "#/pantau"}, "vol.smart", map[string]any{"name": v.Name}))
			}
			if v.Mount == system.DataMount || v.Total == 0 || v.ReadOnly || v.Kind == "image" {
				continue // disk utama punya peringatannya sendiri; image dan volume baca-saja memang selalu "penuh"
			}
			used := 100 * float64(v.Used) / float64(v.Total)
			level := ""
			switch {
			case used >= VolBadPct:
				level = "bad"
			case used >= VolWarnPct:
				level = "warn"
			}
			if level == "" {
				continue
			}
			args := map[string]any{"name": v.Name, "used": fmt.Sprintf("%.0f", used), "free": fmt.Sprintf("%.1f", float64(v.Free)/1e9)}
			out = append(out, coded(Alert{ID: "vol-" + v.Mount, Level: level, Title: "Disk " + v.Name + " hampir penuh", Detail: fmt.Sprintf("%.0f%% terpakai, sisa %.1f GB", used, float64(v.Free)/1e9), Link: "#/pantau"}, "vol.full", args))
		}
	}
	if si != nil && len(ctx.recentVols) > 0 {
		mounted, listed := map[string]bool{}, false
		for _, v := range si.Volumes {
			mounted[v.Mount] = true
			listed = listed || v.Mount == system.DataMount
		}
		// Tanpa disk utama di daftar berarti daftar disk gagal dibaca: jangan menuduh semua disk hilang.
		for _, v := range ctx.recentVols {
			age := now.Unix() - v.LastT
			if !listed || mounted[v.Mount] || age < 0 || age > int64(VolGoneWindow/time.Second) {
				continue
			}
			at := time.Unix(v.LastT, 0).In(now.Location()).Format("15:04")
			out = append(out, coded(Alert{ID: "vol-gone-" + v.Mount, Level: "warn", Title: "Disk " + v.Name + " tidak lagi terpasang", Detail: "Terakhir terlihat pukul " + at + ". Bila sengaja dicabut, abaikan; peringatan ini hilang sendiri dalam 1 jam.", Link: "#/pantau"}, "vol.gone", map[string]any{"name": v.Name, "time": at}))
		}
	}
	if si != nil && si.Mem >= 95 {
		out = append(out, coded(Alert{ID: "mem", Level: "warn", Title: "Memori hampir habis", Detail: fmt.Sprintf("%.0f%% terpakai", si.Mem), Link: "#/pantau"}, "mem.high", map[string]any{"used": fmt.Sprintf("%.0f", si.Mem)}))
	}
	for _, s := range svcs {
		if s.Installed && !s.Optional && s.State != "running" {
			out = append(out, coded(Alert{ID: "svc-" + s.ID, Level: "bad", Title: s.Label + " tidak berjalan", Detail: "Status: " + s.State, Link: "#/aplikasi"}, "svc.down", map[string]any{"name": s.Label, "state": s.State}))
		}
	}
	for _, s := range sites {
		if !s.Enabled {
			continue
		}
		failing := (s.HTTP == 0 && probed) || s.HTTP >= 500
		proj, onDocker := ctx.dockerOwners[s.Target]
		onDocker = onDocker && s.Mode == "proxy"
		switch {
		case failing && onDocker && dockerDown:
			// Docker sengaja/tak sengaja berhenti: bukan kerusakan situs. Level peringatan, dengan sebab dan jalan keluar.
			out = append(out, coded(Alert{ID: "site-" + s.Name, Level: "warn", Title: s.Host + " menunggu Docker", Detail: "Situs ini berjalan di Docker (" + proj + "), dan Docker sedang berhenti", Link: "#/docker"}, "site.docker", map[string]any{"host": s.Host, "project": proj}))
		case s.HTTP == 0 && probed:
			out = append(out, coded(Alert{ID: "site-" + s.Name, Level: "bad", Title: s.Host + " tidak menjawab", Detail: "Pemeriksaan HTTP gagal", Link: "#/website"}, "site.down", map[string]any{"host": s.Host}))
		case s.HTTP >= 500:
			out = append(out, coded(Alert{ID: "site-" + s.Name, Level: "bad", Title: s.Host + " error server", Detail: fmt.Sprintf("HTTP %d", s.HTTP), Link: "#/website"}, "site.error", map[string]any{"host": s.Host, "code": s.HTTP}))
		}
		if s.SSLDays != nil {
			switch {
			case *s.SSLDays <= 0:
				out = append(out, coded(Alert{ID: "ssl-" + s.Name, Level: "bad", Title: "Sertifikat " + s.Host + " kedaluwarsa", Detail: "Perbarui di tab SSL", Link: "#/website"}, "ssl.expired", map[string]any{"host": s.Host}))
			case *s.SSLDays < 14:
				out = append(out, coded(Alert{ID: "ssl-" + s.Name, Level: "warn", Title: "Sertifikat " + s.Host + " segera habis", Detail: fmt.Sprintf("%d hari lagi", *s.SSLDays), Link: "#/website"}, "ssl.soon", map[string]any{"host": s.Host, "n": *s.SSLDays}))
			}
		}
	}
	if si != nil && !si.BackupUnknown { // info backup belum terbaca (disk lambat): jangan menebak "belum ada backup"
		switch {
		case si.Backup != nil && si.Backup.LocMissing:
			out = append(out, coded(Alert{ID: "backup", Level: "warn", Title: "Lokasi backup tidak ditemukan", Detail: "Disk " + si.Backup.Loc + " tidak terpasang. Colok disk; backup berjalan otomatis bila sudah waktunya.", Link: "#/backup"}, "backup.loc", map[string]any{"disk": si.Backup.Loc}))
		case si.Backup == nil:
			out = append(out, coded(Alert{ID: "backup", Level: "warn", Title: "Belum ada backup", Detail: "Jalankan backup pertama", Link: "#/backup"}, "backup.none", nil))
		case now.Unix()-si.Backup.At > backupStaleSeconds(si.Backup):
			out = append(out, coded(Alert{ID: "backup", Level: "warn", Title: "Backup terakhir sudah lama", Detail: fmt.Sprintf("%d jam lalu", (now.Unix()-si.Backup.At)/3600), Link: "#/backup"}, "backup.old", map[string]any{"n": (now.Unix() - si.Backup.At) / 3600}))
		}
	}
	if si != nil && si.Backup != nil && len(si.Backup.Skipped) > 0 {
		names := strings.Join(si.Backup.Skipped, ", ")
		out = append(out, coded(Alert{ID: "backup-partial", Level: "warn", Title: "Backup terakhir hanya sebagian", Detail: "Tidak memuat " + names + ". Nyalakan dari halaman Aplikasi, lalu jalankan backup lagi.", Link: "#/backup"}, "backup.partial", map[string]any{"names": names}))
	}
	if si != nil && si.Backup != nil && si.Backup.Offsite != nil && si.Backup.Offsite.Configured && !si.Backup.Offsite.OK {
		out = append(out, coded(Alert{ID: "offsite", Level: "warn", Title: "Salinan offsite bermasalah", Detail: si.Backup.Offsite.Error, Link: "#/backup"}, "backup.offsite", map[string]any{"err": si.Backup.Offsite.Error}))
	}
	return out
}

// backupStaleSeconds: batas "backup terakhir sudah lama". Jadwal harian atau manual: 36 jam; jadwal tiap N hari: N hari + 12 jam.
func backupStaleSeconds(b *system.BackupInfo) int64 {
	if b.Auto && b.EveryDays > 1 {
		return int64(b.EveryDays)*86400 + 12*3600
	}
	return 36 * 3600
}

// alState: cache peringatan (domain overview).
type alState struct {
	mu         sync.Mutex
	cache      []Alert
	at         time.Time
	refreshing bool
	src        sources
}

// AlertsTTL: umur maksimum peringatan sebelum dihitung ulang.
const AlertsTTL = 30 * time.Second

// computeAlerts menghitung seluruh peringatan. Lambat (ringkasan sistem, daftar layanan, hardware, jaringan,
// exposure: beberapa detik), jadi tidak boleh dijalankan sambil memegang al.mu kecuali saat cache masih kosong.
// prev: peringatan yang terakhir diketahui; yang sumbernya sekarang tidak terbaca dipertahankan (lihat unread.go).
func computeAlerts(a *core.App, src *sources, prev []Alert) []Alert {
	now, u := a.Now(), &unread{}
	started := src.since(now)
	si := system.CachedSystemInfo(a)
	unreadSystem(&si, u)
	svcs, err := services.CachedList(a)
	out := ComputeAlerts(&si, svcs, sites.ListSiteRows(a), now, a.ProbeAddr != "", WithDockerDeps(core.ComposePortOwners(a.Wwwroot)), WithRecentVolumes(RecentVolumes(a)))
	out = append(out, src.services(now, err, u)...)
	out = append(out, disksUnread(a, now, started)...)
	for _, f := range hardware.Findings(hardwareInputs(a, started, prev, u)) {
		link := "#/pantau"
		if f.Link != "" {
			link = f.Link
		}
		out = append(out, coded(Alert{ID: f.ID, Level: f.Level, Title: f.Title, Detail: f.Detail, Link: link}, f.Code, f.Args))
	}
	for _, f := range netmon.Findings(netInputs(a, started, u)) {
		out = append(out, coded(Alert{ID: f.ID, Level: f.Level, Title: f.Title, Detail: f.Detail, Link: "#/pantau"}, f.Code, f.Args))
	}
	for _, f := range warp.Findings(warp.OutageNow(a)) {
		out = append(out, coded(Alert{ID: f.ID, Level: f.Level, Title: f.Title, Detail: f.Detail, Link: "#/sistem/proxy"}, f.Code, f.Args))
	}
	for _, f := range warp.TunFindings(a.Now()) {
		out = append(out, coded(Alert{ID: f.ID, Level: f.Level, Title: f.Title, Detail: f.Detail, Link: "#/sistem/proxy"}, f.Code, f.Args))
	}
	for _, f := range exposure.Findings(exposureInputs(a, started, u)) {
		out = append(out, coded(Alert{ID: f.ID, Level: f.Level, Title: f.Title, Detail: f.Detail, Link: "#/sistem/keamanan"}, f.Code, f.Args))
	}
	for _, f := range auth.LoginFindings(auth.LoginInputsNow(a)) {
		out = append(out, coded(Alert{ID: f.ID, Level: f.Level, Title: f.Title, Detail: f.Detail, Link: "#/keamanan"}, f.Code, f.Args))
	}
	_, hold := updates.ReadAutoState(a.Home)
	return nonNil(u.keep(append(out, autoAlert(hold)...), prev))
}

// CurrentAlerts mengembalikan peringatan aktif (dihitung ulang paling cepat tiap AlertsTTL) dan waktu hitungnya.
// Dipakai handler /api/alerts dan pengirim notifikasi, supaya keduanya selalu melihat hal yang sama.
// Supaya request tidak menunggu perhitungan (beberapa detik), RunAlertsWarmer menyegarkan cache di latar
// sebelum umurnya lewat AlertsTTL; perhitungan sinkron di sini hanya terjadi bila warmer tertinggal (atau di tes).
func CurrentAlerts(a *core.App) ([]Alert, time.Time) {
	al := core.Local[alState](a, "alerts")
	al.mu.Lock()
	defer al.mu.Unlock()
	if al.cache == nil || a.Now().Sub(al.at) > AlertsTTL {
		al.cache, al.at = computeAlerts(a, &al.src, lastKnown(a, al.cache)), a.Now()
		trackAlerts(a, al.cache)
	}
	return nonNil(al.cache), al.at
}

// warmAlerts menghitung peringatan TANPA memegang kunci, lalu menyimpannya. Request yang datang selama
// perhitungan tetap mendapat hasil sebelumnya (masih di bawah AlertsTTL) tanpa menunggu.
func warmAlerts(a *core.App) {
	al := core.Local[alState](a, "alerts")
	al.mu.Lock()
	if al.refreshing {
		al.mu.Unlock()
		return
	}
	al.refreshing = true
	prev := al.cache
	al.mu.Unlock()
	c := computeAlerts(a, &al.src, lastKnown(a, prev))
	trackAlerts(a, c)
	al.mu.Lock()
	al.cache, al.at, al.refreshing = c, a.Now(), false
	al.mu.Unlock()
}

// AlertsWarmEvery: jeda warmer; harus cukup di bawah AlertsTTL dikurangi lama perhitungan (~5-9 dtk).
const AlertsWarmEvery = 15 * time.Second

// RunAlertsWarmer menjaga cache peringatan selalu segar, supaya /api/alerts (navbar, Ringkasan) langsung menjawab.
func RunAlertsWarmer(ctx context.Context, a *core.App) {
	warmAlerts(a)
	tk := time.NewTicker(AlertsWarmEvery)
	defer tk.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-tk.C:
			warmAlerts(a)
		}
	}
}

func Alerts(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	list, at := CurrentAlerts(a)
	core.WriteJSON(w, 200, map[string]any{"alerts": viewAlerts(a, list, ss.UserID), "at": at.Unix(), "notify": NotifyHint(a), "notify_code": notifyCode(a)})
}

// nonNil menyalin daftar dan menjamin hasilnya tidak nil: JSON-nya harus "[]", bukan "null"
// (UI membaca .length langsung; null membuat seluruh aplikasi kosong).
func nonNil(l []Alert) []Alert {
	out := make([]Alert, len(l))
	copy(out, l)
	return out
}

// RecentVolumes: disk tambahan yang terukur dalam VolGoneWindow terakhir.
func RecentVolumes(a *core.App) []SeenVolume {
	win := int64(VolGoneWindow / time.Second)
	out := []SeenVolume{}
	released := system.ReleasedVolumes(a)
	for _, v := range a.Store.VolSeriesAll(a.Now().Unix()-win, win) {
		if v.Kind == "image" || released[v.Mount] >= v.LastT {
			continue // disk image wajar ditutup; yang dilepas dari panel bukan disk yang hilang
		}
		out = append(out, SeenVolume{Mount: v.Mount, Name: v.Name, LastT: v.LastT})
	}
	return out
}
