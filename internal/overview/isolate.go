package overview

import (
	"context"
	"encoding/json"
	"fmt"
	"maps"
	"slices"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/sites"
)

// The sites that run in a box of their own. macOS keeps what a box refused for half a day only, a trial has to end while nobody is looking, and a site whose box
// does not start again is down. Without an isolated site nothing is run here.

const (
	kBoxTrials = "isolate_trials" // JSON: site -> boxTrial

	boxCollect   = 5 * time.Minute  // how often the refusals are saved
	boxLook      = time.Minute      // how often the sites are looked at
	boxRetry     = 5 * time.Minute  // after a trial that could not be ended
	boxTellGap   = 5 * time.Minute  // after a message that did not go out
	boxTellFor   = time.Hour        // how long it is tried again
	boxShown     = 24 * time.Hour   // how long the end of a trial stays in Alerts
	boxFailLooks = 2                // looks in a row: a site that is only starting again is not down
	boxRenewTime = 15 * time.Minute // every site whose trial is over starts again, one after the other
	boxSaveTime  = 3 * time.Minute  // the CLI itself gives the log of macOS two minutes
)

type boxTrial struct {
	Until  int64 `json:"until"`
	Ended  int64 `json:"ended,omitempty"`  // when it was over; 0 = it still runs
	Untold bool  `json:"untold,omitempty"` // the message to the phone did not go out yet
}

type boxWatch struct {
	run                        sync.Mutex // one tick at a time; it can take minutes
	collect, renew, look, tell time.Time  // not before these times again

	mu     sync.Mutex     // guards what the alerts read
	looked bool           // since the panel started
	failed map[string]int // how often in a row a site was found not running
}

func boxTrials(a *core.App) map[string]boxTrial {
	m := map[string]boxTrial{}
	_ = json.Unmarshal([]byte(a.Store.Setting(kBoxTrials, "{}")), &m)
	return m
}

// IsolateTick: one look at the isolated sites.
func IsolateTick(a *core.App, now time.Time) {
	x := core.Local[boxWatch](a, "isolate")
	x.run.Lock()
	defer x.run.Unlock()
	boxes, known := a.Isolated()
	if !known {
		return // whatever was known stays
	}
	trials, over := boxTrials(a), false
	for name, until := range boxes {
		if until > 0 && trials[name].Until != until {
			trials[name] = boxTrial{Until: until}
		}
		over = over || until > 0 && until <= now.Unix()
	}
	if over && !now.Before(x.renew) && a.LockQuick() {
		x.renew = now.Add(boxRetry)
		a.RunLabTimeout([]string{"isolate", "_renew"}, "", boxRenewTime)
		a.Mu.Unlock()
		if boxes, known = a.Isolated(); !known {
			return
		}
	}
	x.trials(a, now, boxes, trials)
	if len(boxes) == 0 {
		x.mu.Lock()
		x.failed = nil
		x.mu.Unlock()
		return
	}
	if !now.Before(x.collect) {
		x.collect = now.Add(boxCollect)
		a.RunLabTimeout([]string{"isolate", "_collect"}, "", boxSaveTime)
	}
	if !now.Before(x.look) && a.Mu.TryLock() { // while another action runs, a site may be starting again
		x.look = now.Add(boxLook)
		states, known, ok := sites.BoxStates(a)
		a.Mu.Unlock()
		x.mu.Lock()
		defer x.mu.Unlock()
		x.looked = true
		if ok && known {
			next := map[string]int{}
			for name := range boxes {
				if states[name].State == "failed" {
					next[name] = x.failed[name] + 1
				}
			}
			x.failed = next
		}
	}
}

// trials notes which trials are over and tells the phone, once. One that the owner ended is no news to them.
func (x *boxWatch) trials(a *core.App, now time.Time, boxes map[string]int64, trials map[string]boxTrial) {
	c := loadConfig(a)
	for _, name := range slices.Sorted(maps.Keys(trials)) {
		k := trials[name]
		until, on := boxes[name]
		switch {
		case !on, k.Ended > 0 && now.Unix()-k.Ended > int64(boxShown/time.Second), k.Ended == 0 && until == 0 && now.Unix() < k.Until:
			delete(trials, name)
			continue
		case k.Ended == 0 && until == 0:
			k.Ended, k.Untold = now.Unix(), c.on()
			x.tell = now
		}
		if k.Untold && now.Unix()-k.Ended > int64(boxTellFor/time.Second) {
			k.Untold = false
		}
		if k.Untold && !now.Before(x.tell) {
			n := ns(a)
			if c.on() && n.rateOK(now) && n.broadcast(a, c, now, mustText(c.Lang, "push.box.t", map[string]any{"name": name}), mustText(c.Lang, "push.box.d", nil), "warn") == nil {
				k.Untold = false
			} else {
				x.tell = now.Add(boxTellGap)
			}
		}
		trials[name] = k
	}
	if b, err := json.Marshal(trials); err == nil && string(b) != a.Store.Setting(kBoxTrials, "{}") {
		_ = a.Store.SetSetting(kBoxTrials, string(b))
	}
}

// boxAlerts adds what there is to say about isolated sites. One that is down takes the place of the alert about the same site: visitors get an error from it, so
// both would be there for one cause, and the end of one would look like a recovery.
func boxAlerts(a *core.App, u *unread, out []Alert) []Alert {
	x := core.Local[boxWatch](a, "isolate")
	x.mu.Lock()
	failed, looked := maps.Clone(x.failed), x.looked
	x.mu.Unlock()
	boxes, _ := a.Isolated()
	for _, name := range slices.Sorted(maps.Keys(boxes)) {
		id := "site-" + name
		if !looked { // the panel just started: whether it is still down is not known yet
			u.id(id)
		}
		if _, paused := a.SiteConf(name); paused || failed[name] < boxFailLooks {
			continue
		}
		host := name + "." + a.TLD
		out = append(slices.DeleteFunc(out, func(y Alert) bool { return y.ID == id }), coded(Alert{ID: id, Level: "bad", Title: fmt.Sprintf("Isolasi situs %s bermasalah", host),
			Detail: "Situsnya mungkin tidak bisa dibuka. Sebabnya ada di tab Publik situs ini.", Link: "#/website/" + name + "/publik"}, boxDown, map[string]any{"host": host}))
	}
	trials := boxTrials(a)
	for _, name := range slices.Sorted(maps.Keys(trials)) {
		if k := trials[name]; k.Ended > 0 && a.Now().Unix()-k.Ended <= int64(boxShown/time.Second) {
			out = append(out, coded(Alert{ID: "isolate-trial-" + name, Level: "warn", Title: fmt.Sprintf("Masa percobaan isolasi %s selesai", name),
				Detail: "Yang tadinya hanya dicatat sekarang ditolak. Daftarnya ada di tab Publik situs ini.", Link: "#/website/" + name + "/publik", Local: true}, "isolate.trial", map[string]any{"name": name}))
		}
	}
	return out
}

const boxDown = "isolate.down"

// RunIsolate has a loop of its own: starting sites again and reading the log of macOS can take minutes, and the public addresses must not wait for that.
func RunIsolate(ctx context.Context, a *core.App) {
	t := time.NewTicker(20 * time.Second)
	defer t.Stop()
	for {
		IsolateTick(a, a.Now())
		select {
		case <-ctx.Done():
			return
		case <-t.C:
		}
	}
}
