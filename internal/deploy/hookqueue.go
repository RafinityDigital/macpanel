package deploy

import (
	"encoding/json"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// HookMinGap: the minimum gap between the end of one webhook deploy and the start of the next one for the same site.
const HookMinGap = 15 * time.Second

// HookWait waits for the rest of the gap before a follow-up deploy. It is a variable so that tests do not really wait.
var HookWait = time.Sleep

// A push that was unfinished when the panel stopped is resumed when the panel runs again, as long as it is not older than hookMaxAge (after that it surprises
// instead of helping) and at most hookMaxResume times (a deploy that itself stops the panel must not keep repeating itself).
const (
	hookMaxAge    = 24 * time.Hour
	hookMaxResume = 2
)

// hookQueue: per site at most one running deploy and ONE pending push (the latest). A deploy always pulls the tip of the branch, so one follow-up is enough for
// any number of pushes that arrive while the site is busy. The latest unfinished push is recorded in the database (see remember). A test copy is a site here,
// with a turn of its own: one branch never waits for another, and never runs twice at the same time.
type hookQueue struct {
	mu     sync.Mutex
	sites  map[string]*hookSlot
	ended  map[string]int64 // when the last run of a copy ended; a site keeps this in its webhook
	resume sync.Once
}

type hookSlot struct{ next *hookPush }

type hookPush struct {
	Branch, Commit, IP string
	At                 int64 // when the push was received
	Resumed            int   // how many times it was resumed because the panel stopped midway
}

func pendingKey(site string) string { return "hook_pending:" + site }

// remember records the push that has to be resumed if the panel stops now; nil = none left. Called with q.mu locked.
func remember(a *core.App, site string, p *hookPush) {
	v := ""
	if p != nil {
		b, _ := json.Marshal(p)
		v = string(b)
	}
	_ = a.Store.SetSetting(pendingKey(site), v)
}

// resumeOnce resumes the pushes that were unfinished when the panel last stopped. The gap is the same as for a follow-up deploy.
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

// start claims the site, then runs first and all pending pushes in the background. Called with q.mu locked.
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

// push takes one push that is already known to be valid: it runs right away, or is remembered when its site is busy or has only just finished. What it did with
// the push goes back to the Git server, where the owner can read it.
func (q *hookQueue) push(a *core.App, site string, p hookPush) map[string]any {
	q.mu.Lock()
	defer q.mu.Unlock()
	remember(a, site, &p)
	if s := q.sites[site]; s != nil {
		s.next = &p
		return map[string]any{"queued": "deploy sedang berjalan; push ini dijalankan sesudahnya"}
	}
	last := q.ended[site]
	if h := a.Store.GetHook(site); h != nil {
		last = max(last, h.LastAt)
	}
	if last != 0 && a.Now().Sub(time.Unix(last, 0)) < HookMinGap {
		q.start(a, site, &hookSlot{next: &p}, func() {})
		return map[string]any{"queued": "terlalu cepat; push ini dijalankan sebentar lagi"}
	}
	run := begin(a, site, p)
	if run == nil {
		remember(a, site, nil)
		return map[string]any{"ignored": "tidak ada yang perlu diperbarui"}
	}
	q.start(a, site, &hookSlot{}, func() { q.finish(a, site, run) })
	return map[string]any{"job": run.id, "status": "berjalan"}
}

func (q *hookQueue) finish(a *core.App, site string, run *hookRun) {
	run.wait(a)
	q.mu.Lock()
	defer q.mu.Unlock()
	if q.ended == nil {
		q.ended = map[string]int64{}
	}
	q.ended[site] = a.Now().Unix()
}

// begin starts what this push asks for, or nothing (nil). Everything is read again here: while the push waited, the webhook may have been turned off, deleted or
// changed, and the copy removed or already brought to this commit.
func begin(a *core.App, site string, p hookPush) *hookRun {
	all, _ := a.Copies()
	c, copied := all.By[site]
	if !copied {
		if h := a.Store.GetHook(site); h != nil && h.Enabled && h.Branch == p.Branch {
			return startHook(a, h, p)
		}
		return nil
	}
	upToDate := c.State == "ok" && len(p.Commit) == 7 && strings.HasPrefix(c.Commit, p.Commit)
	if c.State == "removing" || c.Branch != p.Branch || upToDate || !all.Auto(c.Parent) || a.Store.GetHook(c.Parent) == nil {
		return nil
	}
	return startCopy(a, site, p)
}

// drain runs the pending pushes until none are left, then releases the site.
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
		p := *q.sites[site].next // the latest one, also when it arrived during the wait
		q.sites[site].next = nil
		q.mu.Unlock()
		if run := begin(a, site, p); run != nil {
			q.finish(a, site, run)
		}
	}
}

type hookRun struct {
	id                       int64
	site, action, detail, ip string
	args                     []string
}

func startHook(a *core.App, h *store.Hook, p hookPush) *hookRun {
	steps := strings.Join(h.Steps, ",")
	r := &hookRun{site: h.Site, action: "webhook_deploy", detail: h.Site + " [" + steps + "] " + p.Commit, ip: p.IP, args: []string{"deploy", "run", h.Site, steps}}
	now := a.Now()
	a.Store.SetHookLast(h.Site, now.Unix(), "berjalan")
	r.id = a.Store.AddJob("webhook", "webhook_deploy "+r.detail, "berjalan", "", 0, now)
	a.Store.Audit("webhook", r.action, r.detail+" -> mulai", p.IP, now)
	return r
}

// startCopy updates a test copy. lab takes the tip of the branch from the Git server itself; the commit of the push is only shown.
func startCopy(a *core.App, name string, p hookPush) *hookRun {
	r := &hookRun{site: name, action: core.CopyPush, detail: strings.TrimSpace(name + " " + p.Commit), ip: p.IP, args: []string{"preview", "update", name}}
	now := a.Now()
	r.id = a.Store.AddJob("webhook", "webhook_preview "+r.detail, "berjalan", "", 0, now)
	a.Store.Audit("webhook", r.action, r.detail+" -> mulai", p.IP, now)
	return r
}

func (r *hookRun) wait(a *core.App) {
	a.Mu.Lock()
	res := a.RunLabTimeout(r.args, "", a.LongTimeout)
	a.MutGen.Add(1)
	a.Mu.Unlock()
	st := core.StatusOf(res)
	a.Store.FinishJob(r.id, st, res.Code, res.Out, a.Now())
	a.Store.SetHookLast(r.site, a.Now().Unix(), st) // a copy has no webhook of its own, so this does nothing for it
	a.Store.Audit("webhook", r.action, r.detail+" -> "+st, r.ip, a.Now())
}
