package deploy

import (
	"net/http"
	"regexp"
	"strings"
	"sync"
	"time"

	"github.com/roqianjas/macpanel/internal/core"
	"github.com/roqianjas/macpanel/internal/store"
)

// HookMinGap: jeda minimal antara akhir satu deploy webhook dan awal deploy berikutnya untuk situs yang sama.
const HookMinGap = 15 * time.Second

// HookWait menunggu sisa jeda sebelum deploy susulan. Variabel supaya tes tidak menunggu sungguhan.
var HookWait = time.Sleep

// hookQueue: per situs paling banyak satu deploy berjalan dan SATU push tertunda (yang terbaru). Deploy selalu menarik ujung branch, jadi
// satu kali susulan cukup untuk berapa pun push yang datang selagi sibuk. Hanya di memori: mulai ulang panel membuang yang tertunda.
type hookQueue struct {
	mu    sync.Mutex
	sites map[string]*hookSlot
}

type hookSlot struct{ next *hookPush }

type hookPush struct{ branch, commit, ip string }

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
	if q.sites == nil {
		q.sites = map[string]*hookSlot{}
	}
	if s := q.sites[h.Site]; s != nil {
		s.next = &p
		hookReply(w, 202, map[string]any{"queued": "deploy sedang berjalan; push ini dijalankan sesudahnya"})
		return
	}
	s := &hookSlot{}
	q.sites[h.Site] = s
	a.BG.Add(1)
	if h.LastAt != 0 && a.Now().Sub(time.Unix(h.LastAt, 0)) < HookMinGap {
		s.next = &p
		go func() { defer a.BG.Done(); q.drain(a, h.Site) }()
		hookReply(w, 202, map[string]any{"queued": "terlalu cepat; push ini dijalankan sebentar lagi"})
		return
	}
	run := startHook(a, h, p)
	go func() { defer a.BG.Done(); run.wait(a); q.drain(a, h.Site) }()
	hookReply(w, 202, map[string]any{"job": run.id, "status": "berjalan"})
}

// drain menjalankan push yang tertunda sampai habis, lalu melepas situsnya. Webhook dibaca ulang: bisa sudah dimatikan, dihapus, atau diganti.
func (q *hookQueue) drain(a *core.App, site string) {
	for {
		q.mu.Lock()
		if q.sites[site].next == nil {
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
		if h := a.Store.GetHook(site); h != nil && h.Enabled && h.Branch == p.branch {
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
	r := hookRun{site: h.Site, steps: steps, detail: h.Site + " [" + steps + "] " + shortCommit(p.commit), ip: p.ip}
	now := a.Now()
	a.Store.SetHookLast(h.Site, now.Unix(), "berjalan")
	r.id = a.Store.AddJob("webhook", "webhook_deploy "+r.detail, "berjalan", "", 0, now)
	a.Store.Audit("webhook", "webhook_deploy", r.detail+" -> mulai", p.ip, now)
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
