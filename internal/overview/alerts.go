package overview

import (
	"context"
	"fmt"
	"net/http"
	"slices"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/auth"
	"github.com/RafinityDigital/macpanel/internal/backup"
	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/exposure"
	"github.com/RafinityDigital/macpanel/internal/hardware"
	"github.com/RafinityDigital/macpanel/internal/netmon"
	"github.com/RafinityDigital/macpanel/internal/services"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/system"
	"github.com/RafinityDigital/macpanel/internal/tasks"
	"github.com/RafinityDigital/macpanel/internal/updates"
	"github.com/RafinityDigital/macpanel/internal/warp"
)

type Alert struct {
	ID     string `json:"id"`
	Level  string `json:"level"` // bad | warn
	Title  string `json:"title"`
	Detail string `json:"detail"`
	Link   string `json:"link"`
	// Code + Args: a stable translation key for the UI and the phone messages (Title/Detail stay in Indonesian as the fallback).
	Code string         `json:"code,omitempty"`
	Args map[string]any `json:"args,omitempty"`
	// Local: only shown in the panel, not sent as a message (its sender has a path of its own).
	Local bool `json:"-"`
}

func coded(a Alert, code string, args map[string]any) Alert {
	a.Code, a.Args = code, args
	return a
}

// Thresholds for extra disks: looser than for the main disk (85/92), because it is normal for a storage disk to be quite full.
const (
	VolWarnPct = 90.0
	VolBadPct  = 95.0
)

// AlertOpt adds optional context to ComputeAlerts without changing the existing callers.
type AlertOpt func(*alertCtx)

type alertCtx struct {
	dockerOwners map[string]string
	recentVols   []SeenVolume
}

// SeenVolume: an extra disk with a recent usage sample (LastT = the time of its last sample).
type SeenVolume struct {
	Mount, Name string
	LastT       int64
}

// VolGoneWindow: how long a disk that disappeared is reported. The panel cannot tell a disk that was ejected on purpose from one that dropped off by itself,
// so the alert is temporary and goes away on its own.
const VolGoneWindow = time.Hour

// WithRecentVolumes passes the disks that were measured recently, so that a disk that disappeared can be reported.
func WithRecentVolumes(vs []SeenVolume) AlertOpt {
	return func(c *alertCtx) { c.recentVols = vs }
}

// WithDockerDeps tells the site check which Docker project publishes which loopback port (port -> project), so that a site that is down because Docker stopped
// is not marked as broken.
func WithDockerDeps(owners map[string]string) AlertOpt {
	return func(c *alertCtx) { c.dockerOwners = owners }
}

// backupDiskSoon: how long before the next backup counts as late an unplugged backup disk is reported (seconds). Between two backups it is normal to keep
// that disk somewhere else.
const backupDiskSoon = 36 * 3600

// missingBackupDisk: the alert about a backup disk that is not plugged in, or nil while no backup is near. Once the backup is late it is another alert (its own
// ID), so that it shows as new also for somebody who has marked the first one as read.
func missingBackupDisk(b *system.BackupInfo, now int64) *Alert {
	if b == nil || !b.LocMissing {
		return nil
	}
	age, late := now-b.TurnAt(), backupStaleSeconds(b)
	if age < late-backupDiskSoon {
		return nil
	}
	if age <= late {
		x := coded(Alert{ID: "backup-disk", Level: "warn", Title: "Lokasi backup tidak ditemukan", Detail: "Disk " + b.Loc + " tidak terpasang. Colok disk; backup berjalan otomatis bila sudah waktunya.", Link: "#/backup"}, "backup.loc", map[string]any{"disk": b.Loc})
		return &x
	}
	days := (now - b.At) / 86400
	x := coded(Alert{ID: "backup", Level: "warn", Title: "Backup terlambat, disk " + b.Loc + " tidak terpasang", Detail: fmt.Sprintf("Backup terakhir %d hari lalu. Colok disk itu supaya backup bisa berjalan.", days), Link: "#/backup"}, "backup.late", map[string]any{"disk": b.Loc, "n": days})
	return &x
}

func dockerStopped(svcs []services.ServiceInfo) bool {
	return slices.ContainsFunc(svcs, func(s services.ServiceInfo) bool { return s.ID == "docker" && s.Installed && s.State != "running" })
}

// RunUptime keeps the history of the sites. It gets the state of Docker from here, because domain packages do not import each other.
func RunUptime(ctx context.Context, a *core.App) {
	sites.RunUptime(ctx, a, func() (stopped, known bool) {
		svcs, err := services.CachedList(a)
		return dockerStopped(svcs), err == nil
	})
}

// ComputeAlerts is pure (no I/O) so that it is easy to test. All thresholds are here.
func ComputeAlerts(si *system.SystemInfo, svcs []services.ServiceInfo, sites []sites.SiteRow, now time.Time, probed bool, opts ...AlertOpt) []Alert {
	var ctx alertCtx
	for _, o := range opts {
		o(&ctx)
	}
	dockerDown := dockerStopped(svcs)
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
			if v.Smart == "Failing" { // applies to every disk, including the main disk
				out = append(out, coded(Alert{ID: "smart-" + v.Mount, Level: "bad", Title: "Disk " + v.Name + " melaporkan kerusakan (SMART)", Detail: "Salin data penting dari disk ini sekarang; disk bisa mati kapan saja", Link: "#/pantau"}, "vol.smart", map[string]any{"name": v.Name}))
			}
			if v.Mount == system.DataMount || v.Total == 0 || v.ReadOnly || v.Kind == "image" {
				continue // the main disk has its own alert; images and read-only volumes are always "full" anyway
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
	var bkDisk *Alert
	if si != nil && !si.BackupUnknown {
		bkDisk = missingBackupDisk(si.Backup, now.Unix())
	}
	if si != nil && len(ctx.recentVols) > 0 {
		mounted, listed := map[string]bool{}, false
		for _, v := range si.Volumes {
			mounted[v.Mount] = true
			listed = listed || v.Mount == system.DataMount
		}
		// No main disk in the list means that reading the disk list failed: do not claim that every disk is gone.
		for _, v := range ctx.recentVols {
			age := now.Unix() - v.LastT
			if !listed || mounted[v.Mount] || age < 0 || age > int64(VolGoneWindow/time.Second) {
				continue
			}
			if bkDisk != nil && strings.HasPrefix("/Volumes/"+si.Backup.Loc+"/", v.Mount+"/") {
				continue // the backup alert is about this same disk
			}
			at := time.Unix(v.LastT, 0).In(now.Location()).Format("15:04")
			out = append(out, coded(Alert{ID: "vol-gone-" + v.Mount, Level: "warn", Title: "Disk " + v.Name + " tidak lagi terpasang", Detail: "Terakhir terlihat pukul " + at + ". Bila sengaja dicabut, abaikan; peringatan ini hilang sendiri dalam 1 jam.", Link: "#/pantau"}, "vol.gone", map[string]any{"name": v.Name, "time": at}))
		}
	}
	if si != nil && si.Mem >= 95 {
		out = append(out, coded(Alert{ID: "mem", Level: "warn", Title: "Memori hampir habis", Detail: fmt.Sprintf("%.0f%% terpakai", si.Mem), Link: "#/pantau"}, "mem.high", map[string]any{"used": fmt.Sprintf("%.0f", si.Mem)}))
	}
	for _, s := range svcs {
		if s.Installed && !s.Optional && s.State != "running" && !s.Off {
			out = append(out, coded(Alert{ID: "svc-" + s.ID, Level: "bad", Title: s.Label + " tidak berjalan", Detail: "Status: " + s.State, Link: "#/aplikasi"}, "svc.down", map[string]any{"name": s.Label, "state": s.State}))
		}
	}
	for _, s := range sites {
		if !s.Enabled || s.Copy != nil { // copyAlerts has what there is to say about a test copy
			continue
		}
		proj := s.Project(ctx.dockerOwners)
		switch {
		case s.Failing(probed) && proj != "" && dockerDown:
			// Docker stopped, on purpose or not: the site is not broken. Warning level, with the cause and the way out.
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
	if si != nil && !si.BackupUnknown { // backup info not read yet (slow disk): do not guess "no backups yet"
		switch {
		case si.Backup != nil && si.Backup.LocMissing:
			if bkDisk != nil {
				out = append(out, *bkDisk)
			}
		case si.Backup == nil:
			out = append(out, coded(Alert{ID: "backup", Level: "warn", Title: "Belum ada backup", Detail: "Jalankan backup pertama", Link: "#/backup"}, "backup.none", nil))
		case now.Unix()-si.Backup.At > backupStaleSeconds(si.Backup):
			out = append(out, coded(Alert{ID: "backup", Level: "warn", Title: "Backup terakhir sudah lama", Detail: fmt.Sprintf("%d jam lalu", (now.Unix()-si.Backup.At)/3600), Link: "#/backup"}, "backup.old", map[string]any{"n": (now.Unix() - si.Backup.At) / 3600}))
		case now.Unix()-si.Backup.TurnAt() > backupStaleSeconds(si.Backup):
			// There is a recent backup, but it was made for an update and is deleted soon. Without this a schedule that stopped working stays unnoticed.
			hours := (now.Unix() - si.Backup.TurnAt()) / 3600
			out = append(out, coded(Alert{ID: "backup", Level: "warn", Title: "Backup terjadwal terlambat", Detail: fmt.Sprintf("Yang terakhir %d jam lalu. Backup sebelum pembaruan tidak menggantikannya.", hours), Link: "#/backup"}, "backup.sched", map[string]any{"n": hours}))
		}
	}
	if si != nil && si.Backup != nil && len(si.Backup.Skipped) > 0 {
		names := strings.Join(si.Backup.Skipped, ", ")
		out = append(out, coded(Alert{ID: "backup-partial", Level: "warn", Title: "Backup terakhir hanya sebagian", Detail: "Tidak memuat " + names + ". Nyalakan dari halaman Aplikasi, atau Docker untuk yang bertanda (Docker), lalu jalankan backup lagi.", Link: "#/backup"}, "backup.partial", map[string]any{"names": names}))
	}
	if si != nil && si.Backup != nil && si.Backup.Offsite != nil && si.Backup.Offsite.Configured && !si.Backup.Offsite.OK {
		out = append(out, coded(Alert{ID: "offsite", Level: "warn", Title: "Salinan offsite bermasalah", Detail: si.Backup.Offsite.Error, Link: "#/backup"}, "backup.offsite", map[string]any{"err": si.Backup.Offsite.Error}))
	}
	return out
}

// backupStaleSeconds: the limit for "the last backup is old". Daily schedule or manual: 36 hours; a schedule of every N days: N days + 12 hours.
func backupStaleSeconds(b *system.BackupInfo) int64 {
	if b.Auto && b.EveryDays > 1 {
		return int64(b.EveryDays)*86400 + 12*3600
	}
	return 36 * 3600
}

// alState: the alert cache (overview domain).
type alState struct {
	mu         sync.Mutex
	cache      []Alert
	at         time.Time
	refreshing bool
	src        sources
}

// AlertsTTL: the maximum age of the alerts before they are computed again.
const AlertsTTL = 30 * time.Second

// computeAlerts computes all alerts. Slow (system summary, service list, hardware, network, exposure: a few seconds), so it must not run while holding al.mu
// unless the cache is still empty.
// prev: the last known alerts; the ones whose source cannot be read right now are kept (see unread.go).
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
	out = append(out, loginAlerts(a, "")...)
	found, unsure, read := tasks.Findings(a)
	u.id(unsure...)
	if !read {
		u.prefix("task-")
	}
	for _, f := range found {
		out = append(out, coded(Alert{ID: f.ID, Level: "bad", Title: f.Title, Detail: f.Detail, Link: f.Link}, f.Code, f.Args))
	}
	out = append(out, guardAlerts(a, u)...)
	out = append(out, safeData(a)...)
	out = append(out, oldParts(a)...)
	out = append(out, copyAlerts(a, u)...)
	out = boxAlerts(a, u, out)
	_, hold := updates.ReadAutoState(a.Home)
	out = append(out, panelNews(updates.NewPanelVersion(a))...)
	return nonNil(u.keep(append(out, autoAlert(hold)...), prev))
}

// loginAlerts: an empty user = all accounts.
func loginAlerts(a *core.App, user string) []Alert {
	out := []Alert{}
	for _, f := range auth.LoginFindings(auth.LoginInputsNow(a, user)) {
		out = append(out, coded(Alert{ID: f.ID, Level: f.Level, Title: f.Title, Detail: f.Detail, Link: "#/keamanan"}, f.Code, f.Args))
	}
	return out
}

// forReader: the list as this account may see it. Of the alerts about signing in, one that may not see who else does gets its own in their place, when it has any.
func forReader(a *core.App, list []Alert, ss *store.Session) []Alert {
	about := func(x Alert) bool { return strings.HasPrefix(x.ID, store.LoginAlert) }
	if core.SeesAllLogins(ss) || !slices.ContainsFunc(list, about) {
		return list
	}
	own := loginAlerts(a, ss.User)
	out := make([]Alert, 0, len(list))
	for _, x := range list {
		if about(x) {
			i := slices.IndexFunc(own, func(o Alert) bool { return o.ID == x.ID })
			if i < 0 {
				continue
			}
			x = own[i]
		}
		out = append(out, x)
	}
	return out
}

// safeData: work that could be lost. A backup that did not pass its restore test, and commits that have been on this Mac only for more than a week.
func safeData(a *core.App) []Alert {
	out := []Alert{}
	if name, bad := backup.DrillFailed(a); name != "" {
		parts := strings.Join(bad, ", ")
		out = append(out, coded(Alert{ID: "backup-drill", Level: "bad", Title: "Backup tidak lolos uji pulih", Detail: "Backup " + name + ": " + parts + " tidak bisa dipulihkan. Jalankan backup baru, lalu uji lagi.", Link: "#/backup"}, "backup.drill", map[string]any{"name": name, "parts": parts}))
	}
	if names, days := deploy.ReposWaiting(a); len(names) > 0 {
		n, shown := len(names), strings.Join(names[:min(len(names), 3)], ", ")
		out = append(out, coded(Alert{ID: "repos", Level: "warn", Title: "Commit belum dikirim ke server git", Detail: fmt.Sprintf("%s: yang tertua sudah %d hari hanya ada di Mac ini.", shown, days), Link: "#/backup/repo"}, "repos.waiting", map[string]any{"names": shown, "n": days, "repos": n}))
	}
	return out
}

// oldParts: software that gets no fixes, or that needs one.
func oldParts(a *core.App) []Alert {
	out := []Alert{}
	out = append(out, publicAlerts(a)...)
	if names, n := updates.CriticalPkgs(a); n > 0 {
		shown := atMost(names, 3)
		out = append(out, coded(Alert{ID: "pkgs", Level: "warn", Title: "Paket proyek punya celah kritis", Detail: fmt.Sprintf("%s: %d paket perlu diperbarui.", shown, n), Link: "#/pembaruan/celah"}, "pkgs.critical", map[string]any{"names": shown, "n": n}))
	}
	ended, soon, days := updates.SupportEnding(a)
	if len(ended) > 0 {
		shown := atMost(ended, 3)
		out = append(out, coded(Alert{ID: "support", Level: "warn", Title: "Versi yang dipakai sudah habis dukungan", Detail: shown + " tidak lagi mendapat perbaikan keamanan.", Link: "#/pembaruan/dukungan"}, "support.ended", map[string]any{"names": shown}))
	}
	if len(soon) > 0 {
		shown := atMost(soon, 3)
		out = append(out, coded(Alert{ID: "support-soon", Level: "warn", Title: "Dukungan versi segera berakhir", Detail: fmt.Sprintf("%s: perbaikan keamanan berhenti dalam %d hari.", shown, days), Link: "#/pembaruan/dukungan"}, "support.soon", map[string]any{"names": shown, "n": days}))
	}
	return out
}

// CurrentAlerts returns the active alerts (computed again at most once per AlertsTTL) and when they were computed. The handler of /api/alerts and the
// notification sender both use it, so that they always see the same thing. To keep requests from waiting for the computation (a few seconds), RunAlertsWarmer
// refreshes the cache in the background before its age passes AlertsTTL; a synchronous computation here happens only if the warmer falls behind (or in tests).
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

// KnownAlerts returns what CurrentAlerts last computed and when, without computing anything: the menu bar app must not wait. A zero time = nothing yet.
func KnownAlerts(a *core.App) ([]Alert, time.Time) {
	al := core.Local[alState](a, "alerts")
	al.mu.Lock()
	defer al.mu.Unlock()
	return nonNil(al.cache), al.at
}

// warmAlerts computes the alerts WITHOUT holding the lock, then stores them. Requests that arrive meanwhile get the previous result (still under AlertsTTL)
// without waiting.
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

// AlertsWarmEvery: the interval of the warmer; must stay well below AlertsTTL minus the time a computation takes (~5-9 s).
const AlertsWarmEvery = 15 * time.Second

// RunAlertsWarmer keeps the alert cache fresh, so that /api/alerts (navbar, Overview) answers at once.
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
	core.WriteJSON(w, 200, map[string]any{"alerts": viewAlerts(a, forReader(a, list, ss), ss.UserID), "at": at.Unix(), "notify": NotifyHint(a), "notify_code": notifyCode(a)})
}

// nonNil copies the list and guarantees a non-nil result: its JSON must be "[]", not "null" (the UI reads .length directly; null blanks the whole app).
func nonNil(l []Alert) []Alert {
	out := make([]Alert, len(l))
	copy(out, l)
	return out
}

// RecentVolumes: the extra disks that were measured within the last VolGoneWindow.
func RecentVolumes(a *core.App) []SeenVolume {
	win := int64(VolGoneWindow / time.Second)
	out := []SeenVolume{}
	released := system.ReleasedVolumes(a)
	for _, v := range a.Store.VolSeriesAll(a.Now().Unix()-win, win) {
		if v.Kind == "image" || released[v.Mount] >= v.LastT {
			continue // closing a disk image is normal; a disk released from the panel is not a missing disk
		}
		out = append(out, SeenVolume{Mount: v.Mount, Name: v.Name, LastT: v.LastT})
	}
	return out
}
