package overview

import (
	"context"
	"encoding/json"
	"fmt"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/sites"
)

// Sites that are open to the internet without a time limit. A random address does not come back by itself after a restart of the Mac, and when it does it is a
// new one. This starts them again and tells the user the new address, in the panel and through the channels of the Notifications cards. An address on the
// domain of the owner stays the same, so there is never news about it.

const (
	kPublicAddr   = "public_addresses" // JSON: site -> publicAddr
	publicResume  = 5 * time.Minute    // how often lab is asked whether a tunnel has to be started again
	publicNews    = 24 * time.Hour     // how long the new address stays in Alerts
	publicTell    = time.Hour          // how long a message that did not go out is tried again
	publicTellGap = 5 * time.Minute
)

type publicAddr struct {
	URL     string `json:"url"`
	Started int64  `json:"started"`
	Changed int64  `json:"changed,omitempty"` // unix time at which the address became another one
	Untold  bool   `json:"untold,omitempty"`  // the message to the phone did not go out yet
}

type publicState struct {
	mu           sync.Mutex
	resume, tell time.Time // not before these times again
}

func publicAddrs(a *core.App) map[string]publicAddr {
	m := map[string]publicAddr{}
	_ = json.Unmarshal([]byte(a.Store.Setting(kPublicAddr, "{}")), &m)
	return m
}

// PublicTick: one look at the open sites.
func PublicTick(a *core.App, now time.Time) {
	x := core.Local[publicState](a, "public")
	x.mu.Lock()
	defer x.mu.Unlock()
	open, known := sites.OpenForever(a), publicAddrs(a)
	if len(open) > 0 && !now.Before(x.resume) && a.LockQuick() {
		a.RunLabTimeout([]string{"public", "resume"}, "", time.Minute)
		a.Mu.Unlock()
		x.resume = now.Add(publicResume)
		open = sites.OpenForever(a)
	}
	next, c := map[string]publicAddr{}, loadConfig(a)
	for _, s := range open {
		k, ok := known[s.Name]
		switch {
		case s.URL == "": // still connecting
			if ok && k.Started == s.Started {
				next[s.Name] = k
			}
			continue
		case !ok || k.Started != s.Started || s.Fixed: // opened by the user just now, who sees the address on the page; or one that never changes by itself
			k = publicAddr{URL: s.URL, Started: s.Started}
		case k.URL != s.URL:
			k.URL, k.Changed, k.Untold = s.URL, now.Unix(), c.on()
			x.tell = now
		}
		if k.Untold && now.Unix()-k.Changed > int64(publicTell/time.Second) {
			k.Untold = false
		}
		if k.Untold && !now.Before(x.tell) {
			n := ns(a)
			title, body := mustText(c.Lang, "push.addr.t", map[string]any{"name": s.Name}), mustText(c.Lang, "push.addr.d", map[string]any{"url": s.URL})
			if c.on() && n.rateOK(now) && n.broadcast(a, c, now, title, body, "warn") == nil {
				k.Untold = false
			} else {
				x.tell = now.Add(publicTellGap)
			}
		}
		next[s.Name] = k
	}
	if b, err := json.Marshal(next); err == nil && string(b) != a.Store.Setting(kPublicAddr, "{}") {
		_ = a.Store.SetSetting(kPublicAddr, string(b))
	}
}

// publicAlerts: the new addresses of the last day.
func publicAlerts(a *core.App) []Alert {
	var out []Alert
	known := publicAddrs(a)
	for _, s := range sites.OpenForever(a) {
		k := known[s.Name]
		if k.Changed == 0 || k.URL != s.URL || a.Now().Unix()-k.Changed > int64(publicNews/time.Second) {
			continue
		}
		out = append(out, coded(Alert{ID: "public-" + s.Name, Level: "warn", Title: fmt.Sprintf("Alamat publik %s berganti", s.Name), Detail: fmt.Sprintf("Alamat barunya %s. Bagikan lagi ke yang memakainya.", s.URL),
			Link: "#/website/" + s.Name, Local: true}, "public.moved", map[string]any{"name": s.Name, "url": s.URL}))
	}
	return out
}

// RunPublic also tells the phone about blocks (guard.go). It watches from the start of the panel: right after a restart of the Mac the sites have to come back soon.
func RunPublic(ctx context.Context, a *core.App) {
	t := time.NewTicker(20 * time.Second)
	defer t.Stop()
	for {
		PublicTick(a, a.Now())
		GuardTick(a, a.Now())
		select {
		case <-ctx.Done():
			return
		case <-t.C:
		}
	}
}
