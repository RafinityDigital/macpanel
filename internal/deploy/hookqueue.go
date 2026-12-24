package deploy

import (
	"encoding/json"
	"net/http"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// HookMinGap: jeda minimal antara akhir satu deploy webhook dan awal deploy berikutnya untuk situs yang sama.
const HookMinGap = 15 * time.Second

// HookWait menunggu sisa jeda sebelum deploy susulan. Variabel supaya tes tidak menunggu sungguhan.
var HookWait = time.Sleep

// Push yang belum selesai saat panel mati dilanjutkan setelah hidup lagi, selama belum lebih dari hookMaxAge (sesudah itu mengejutkan, bukan membantu)
// dan paling banyak hookMaxResume kali (deploy yang justru mematikan panel tidak boleh mengulang dirinya terus).
const (
	hookMaxAge    = 24 * time.Hour
	hookMaxResume = 2
)

// hookQueue: per situs paling banyak satu deploy berjalan dan SATU push tertunda (yang terbaru). Deploy selalu menarik ujung branch, jadi
// satu kali susulan cukup untuk berapa pun push yang datang selagi sibuk. Push terbaru yang belum selesai dicatat di database (lihat remember).
type hookQueue struct {
	mu     sync.Mutex
	sites  map[string]*hookSlot
	resume sync.Once
}

type hookSlot struct{ next *hookPush }

type hookPush struct {
	Branch, Commit, IP string
	At                 int64 // kapan push diterima
	Resumed            int   // berapa kali sudah dilanjutkan karena panel mati di tengah
}

func pendingKey(site string) string { return "hook_pending:" + site }

// remember mencatat push yang harus dilanjutkan bila panel mati sekarang; nil = tidak ada lagi. Dipanggil dengan q.mu terkunci.
func remember(a *core.App, site string, p *hookPush) {
	v := ""
	if p != nil {
		b, _ := json.Marshal(p)
		v = string(b)
	}
	_ = a.Store.SetSetting(pendingKey(site), v)
}

// resumeOnce melanjutkan push yang belum selesai saat panel terakhir mati. Jedanya sama dengan deploy susulan.
func (q *hookQueue) resumeOnce(a *core.App) {
	q.resume.Do(func() {
		q.mu.Lock()
		defer q.mu.Unlock()
		files, _ := filepath.Glob(a.SiteFile("*"))
		for _, f := range files {
			site := strings.TrimSuffix(filepath.Base(f), ".conf")
			v := a.Store.Setting(pendingKey(site), "")
			if v == "" {
				continue
			}
			var p hookPush
			if json.Unmarshal([]byte(v), &p) != nil || p.Resumed >= hookMaxResume || a.Now().Sub(time.Unix(p.At, 0)) > hookMaxAge {
				remember(a, site, nil)
				continue
			}
			p.Resumed++
			remember(a, site, &p)
			q.start(a, site, &hookSlot{next: &p}, func() {})
		}
	})
}

// start memegang situs lalu menjalankan first dan semua push yang tertunda di latar. Dipanggil dengan q.mu terkunci.
func (q *hookQueue) start(a *core.App, site string, s *hookSlot, first func()) {
	if q.sites == nil {
		q.sites = map[string]*hookSlot{}
	}
	q.sites[site] = s
	a.BG.Add(1)
	go func() { defer a.BG.Done(); first(); q.drain(a, site) }()
}

func hooksOf(a *core.App) *hookQueue { return core.Local[hookQueue](a, "deploy-hooks") }

var notHex = regexp.MustCompile(`[^0-9a-f]`)

func shortCommit(s string) string {
	if len(s) > 7 {
		s = s[:7]
	}
	return notHex.ReplaceAllString(s, "")
}

// push menerima satu push yang sudah sah: langsung dijalankan, atau diingat bila situsnya sibuk atau baru saja selesai.
func (q *hookQueue) push(a *core.App, w http.ResponseWriter, h *store.Hook, p hookPush) {
	q.mu.Lock()
	defer q.mu.Unlock()
	remember(a, h.Site, &p)
	if s := q.sites[h.Site]; s != nil {
		s.next = &p
		hookReply(w, 202, map[string]any{"queued": "deploy sedang berjalan; push ini dijalankan sesudahnya"})
		return
	}
	if h.LastAt != 0 && a.Now().Sub(time.Unix(h.LastAt, 0)) < HookMinGap {
		q.start(a, h.Site, &hookSlot{next: &p}, func() {})
		hookReply(w, 202, map[string]any{"queued": "terlalu cepat; push ini dijalankan sebentar lagi"})
		return
	}
	run := startHook(a, h, p)
	q.start(a, h.Site, &hookSlot{}, func() { run.wait(a) })
	hookReply(w, 202, map[string]any{"job": run.id, "status": "berjalan"})
}

// drain menjalankan push yang tertunda sampai habis, lalu melepas situsnya. Webhook dibaca ulang: bisa sudah dimatikan, dihapus, atau diganti.
func (q *hookQueue) drain(a *core.App, site string) {
	for {
		q.mu.Lock()
		if q.sites[site].next == nil {
			remember(a, site, nil)
			delete(q.sites, site)
			q.mu.Unlock()
			return
		}
		q.mu.Unlock()
		HookWait(HookMinGap)
		q.mu.Lock()
		p := *q.sites[site].next // yang terbaru, termasuk yang datang selama menunggu
		q.sites[site].next = nil
		q.mu.Unlock()
		if h := a.Store.GetHook(site); h != nil && h.Enabled && h.Branch == p.Branch {
			startHook(a, h, p).wait(a)
		}
	}
}

type hookRun struct {
	id                      int64
	site, steps, detail, ip string
}

func startHook(a *core.App, h *store.Hook, p hookPush) hookRun {
	steps := strings.Join(h.Steps, ",")
	r := hookRun{site: h.Site, steps: steps, detail: h.Site + " [" + steps + "] " + p.Commit, ip: p.IP}
	now := a.Now()
	a.Store.SetHookLast(h.Site, now.Unix(), "berjalan")
	r.id = a.Store.AddJob("webhook", "webhook_deploy "+r.detail, "berjalan", "", 0, now)
	a.Store.Audit("webhook", "webhook_deploy", r.detail+" -> mulai", p.IP, now)
	return r
}

func (r hookRun) wait(a *core.App) {
	a.Mu.Lock()
	res := a.RunLabTimeout([]string{"deploy", "run", r.site, r.steps}, "", a.LongTimeout)
	a.Mu.Unlock()
	st := core.StatusOf(res)
	a.Store.FinishJob(r.id, st, res.Code, res.Out, a.Now())
	a.Store.SetHookLast(r.site, a.Now().Unix(), st)
	a.Store.Audit("webhook", "webhook_deploy", r.detail+" -> "+st, r.ip, a.Now())
}
