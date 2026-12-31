package overview

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/traffic"
)

// What the automatic blocking and the emergency mode say, in the panel and on the phone. A message leaves this Mac, so it only has a number: no address of a
// visitor, no page, and no sentence of nginx, which can have both.

const (
	kGuardTold = "guard_told" // JSON: guardTold

	guardShown  = 24 * time.Hour   // how long a block stays in Alerts
	guardBurst  = 10 * time.Minute // guardMany addresses within this time look like an attack from many places
	guardMany   = 20
	guardStuck  = 10 * time.Minute
	guardSilent = time.Hour       // between two messages
	guardRetry  = 5 * time.Minute // after a message that did not go out
)

type guardTold struct {
	At   int64 `json:"at"`   // the last message
	Upto int64 `json:"upto"` // the last block in the history that was told, or that nobody wanted to be told
}

type guardNews struct {
	mu   sync.Mutex
	next time.Time
}

// guardAlerts: the first two are the same news as the messages below, or something that the owner switched on, so they stay in the panel.
func guardAlerts(a *core.App, u *unread) []Alert {
	var out []Alert
	now := a.Now()
	day, err := a.Store.GuardCount(now.Add(-guardShown).Unix())
	if err != nil {
		u.id("guard_block", "guard_many")
	} else if day > 0 {
		out = append(out, coded(Alert{ID: "guard_block", Level: "warn", Title: "Ada alamat yang diblokir otomatis", Detail: fmt.Sprintf("%d alamat dalam 24 jam terakhir. Periksa bila ada yang salah blokir.", day),
			Link: "#/waf/blokir", Local: true}, "guard.block", map[string]any{"n": day}))
	}
	many := Alert{ID: "guard_many", Level: "bad", Title: "Situs publik sedang diserang dari banyak alamat", Link: "#/waf"}
	if traffic.GuardFlooded(a, guardBurst) {
		many.Detail = "Alamatnya terlalu banyak untuk diblokir satu per satu. Bila situs Anda terganggu, nyalakan mode darurat."
		out = append(out, coded(many, "guard.flood", nil))
	} else if n, err := a.Store.GuardCount(now.Add(-guardBurst).Unix()); err == nil && n >= guardMany {
		many.Detail = fmt.Sprintf("%d alamat diblokir dalam 10 menit. Bila situs Anda terganggu, nyalakan mode darurat.", n)
		out = append(out, coded(many, "guard.many", map[string]any{"n": n}))
	}
	if since, _ := traffic.GuardStuck(a); !since.IsZero() && now.Sub(since) >= guardStuck {
		at := since.In(now.Location()).Format("15:04")
		out = append(out, coded(Alert{ID: "guard_fail", Level: "warn", Title: "Blokir otomatis belum bisa diterapkan", Detail: "Daftarnya tidak bisa diperbarui sejak pukul " + at + ". Sebabnya ada di halaman WAF.",
			Link: "#/waf/blokir"}, "guard.fail", map[string]any{"time": at}))
	}
	body := Alert{ID: "guard_body", Level: "warn", Title: "Isi formulir sedang tidak diperiksa", Detail: "Pemeriksanya berhenti dan tidak bisa dinyalakan lagi. Situs Anda tetap berjalan seperti biasa.", Link: "#/waf/situs"}
	switch down, blocked, known := traffic.BodyDown(a); {
	case !known:
		u.id(body.ID)
	case down && blocked > 0: // the owner counts on it: this one also goes to the phone with the usual settings
		body.Level, body.Detail = "bad", fmt.Sprintf("Pemeriksanya berhenti dan tidak bisa dinyalakan lagi. %d situs dengan mode Blokir tetap terbuka, dan isi formulirnya sampai ke aplikasi tanpa diperiksa.", blocked)
		out = append(out, coded(body, "guard.bodyBlock", map[string]any{"n": blocked}))
	case down:
		out = append(out, coded(body, "guard.body", nil))
	}
	g, err := core.ReadGuard(a)
	switch {
	case err != nil && !errors.Is(err, os.ErrNotExist):
		u.id("urgent")
	case g.Urgent.Level == "maint":
		out = append(out, coded(Alert{ID: "urgent", Level: "warn", Title: "Mode darurat menyala", Detail: "Pengunjung dari internet melihat halaman perawatan di semua situs publik.", Link: "#/waf", Local: true}, "guard.maint", nil))
	case g.Urgent.Level == "cut":
		out = append(out, coded(Alert{ID: "urgent", Level: "warn", Title: "Mode darurat menyala", Detail: "Semua situs publik terputus dari internet.", Link: "#/waf", Local: true}, "guard.cut", nil))
	}
	return out
}

// GuardTick tells the phone about new blocks: the first at once, then at most once an hour with how many there were.
func GuardTick(a *core.App, now time.Time) {
	x := core.Local[guardNews](a, "guardnews")
	x.mu.Lock()
	defer x.mu.Unlock()
	var told guardTold
	_ = json.Unmarshal([]byte(a.Store.Setting(kGuardTold, "{}")), &told)
	n, last, err := a.Store.GuardNews(told.Upto)
	if err != nil || last == told.Upto {
		return
	}
	save := func() {
		told.Upto = last
		if b, err := json.Marshal(told); err == nil {
			_ = a.Store.SetSetting(kGuardTold, string(b))
		}
	}
	c := loadConfig(a)
	if n == 0 || !c.on() { // whoever turns the messages on later does not get the old ones
		save()
		return
	}
	s := ns(a)
	if now.Before(x.next) || now.Unix()-told.At < int64(guardSilent/time.Second) || !s.rateOK(now) {
		return
	}
	if s.broadcast(a, c, now, mustText(c.Lang, "push.guard.t", nil), mustText(c.Lang, "push.guard.d", map[string]any{"n": n}), "warn") != nil {
		x.next = now.Add(guardRetry)
		return
	}
	told.At = now.Unix()
	save()
}
