package overview

import (
	"errors"
	"fmt"
	"net/http"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/backup"
	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/deploy"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/system"
	"github.com/RafinityDigital/macpanel/internal/updates"
)

// The weekly summary: one message through the channels of the Notifications cards, at an hour of the user's choice. It says how things stand, also when nothing is
// wrong, so that silence is never mistaken for "all is well". Only counts and names, no path, address or secret.

const (
	kWeekly     = "notify_weekly"      // "1" = on
	kWeeklyAt   = "notify_weekly_at"   // "<day 0-6, 0 = Sunday> <hour>"
	kWeeklySent = "notify_weekly_sent" // unix time of the last summary
	kWeeklyFrom = "notify_weekly_from" // unix time of the last change of the settings: an hour before that is not caught up
	weekRetry   = 15 * time.Minute
	week        = 7 * 24 * time.Hour
)

type weeklyState struct {
	mu   sync.Mutex
	next time.Time // not before this time again, after a message that did not go out
}

func weeklyAt(a *core.App) (day, hour int) {
	d, h, _ := strings.Cut(a.Store.Setting(kWeeklyAt, "1 8"), " ")
	day, e1 := strconv.Atoi(d)
	hour, e2 := strconv.Atoi(h)
	if errors.Join(e1, e2) != nil || !weeklyOK(day, hour) {
		return 1, 8
	}
	return day, hour
}

func unixSetting(a *core.App, key string) int64 {
	n, _ := strconv.ParseInt(a.Store.Setting(key, "0"), 10, 64)
	return n
}

func weeklyOK(day, hour int) bool { return day >= 0 && day <= 6 && hour >= 0 && hour <= 23 }

// lastSlot: the last time at which the summary was planned, seen from now.
func lastSlot(now time.Time, day, hour int) time.Time {
	t := time.Date(now.Year(), now.Month(), now.Day()-(int(now.Weekday())-day+7)%7, hour, 0, 0, 0, now.Location())
	if t.After(now) {
		return time.Date(t.Year(), t.Month(), t.Day()-7, hour, 0, 0, 0, now.Location())
	}
	return t
}

func atMost(names []string, n int) string {
	if len(names) <= n {
		return strings.Join(names, ", ")
	}
	return strings.Join(names[:n], ", ") + fmt.Sprintf(" (+%d)", len(names)-n)
}

// weeklyText: title and body, one fact per line. What is not known is left out instead of guessed.
func weeklyText(a *core.App, lang string) (title, body string) {
	var lines []string
	say := func(key string, args map[string]any) { lines = append(lines, mustText(lang, "push.week."+key, args)) }
	now := a.Now()

	list, _ := CurrentAlerts(a)
	bad, warn := 0, 0
	for _, al := range list {
		if al.Level == "bad" {
			bad++
		} else {
			warn++
		}
	}
	if bad+warn == 0 {
		say("calm", nil)
	} else {
		say("alerts", map[string]any{"bad": bad, "warn": warn})
	}

	si := system.CachedSystemInfo(a)
	if !si.BackupUnknown {
		switch b := si.Backup; {
		case b == nil || b.At == 0:
			say("backupNone", nil)
		case now.Unix()-b.At < 86400:
			say("backupToday", nil)
		default:
			say("backup", map[string]any{"n": (now.Unix() - b.At) / 86400})
		}
		if si.Backup != nil && si.Backup.LocMissing {
			say("diskOut", map[string]any{"name": si.Backup.Loc})
		}
	}
	switch backup.DrillState(a) {
	case "ok":
		say("drillOk", nil)
	case "bad":
		say("drillBad", nil)
	}

	down := sitesDown(a, now.Add(-week))
	outages, _ := a.Store.OutageSums(now.Add(-week).Unix(), now.Unix())
	if len(down) > 0 {
		say("sitesDown", map[string]any{"names": atMost(down, 5)})
	} else if len(outages) == 0 {
		say("sitesOk", nil)
	}
	if len(outages) > 0 {
		n := 0
		for _, o := range outages {
			n += o.N
		}
		say("outages", map[string]any{"n": n, "name": outages[0].Site, "time": spanText(lang, outages[0].Longest)})
	}
	if si.DiskTotal > 0 {
		say("disk", map[string]any{"free": si.DiskFree / 1e9, "total": si.DiskTotal / 1e9})
	}
	if n, ok := updates.Waiting(a); ok && n > 0 {
		say("updates", map[string]any{"n": n})
	}
	if names, n := updates.CriticalPkgs(a); n > 0 {
		say("pkgs", map[string]any{"n": n, "names": atMost(names, 5)})
	}
	if ended, soon, _ := updates.SupportEnding(a); len(ended)+len(soon) > 0 {
		say("support", map[string]any{"names": atMost(append(ended, soon...), 5)})
	}
	open := []string{}
	for _, s := range sites.OpenForever(a) {
		if !s.Paused {
			open = append(open, s.Name)
		}
	}
	if len(open) > 0 {
		say("open", map[string]any{"names": atMost(open, 5)})
	}
	if names, _ := deploy.ReposWaiting(a); len(names) > 0 {
		say("repos", map[string]any{"names": atMost(names, 5)})
	}
	return mustText(lang, "push.week.t", nil), strings.Join(lines, "\n")
}

// spanText: how long something took, in one unit.
func spanText(lang string, seconds int64) string {
	switch m := (seconds + 30) / 60; {
	case m < 120:
		return mustText(lang, "push.week.min", map[string]any{"n": m})
	case m < 48*60:
		return mustText(lang, "push.week.hours", map[string]any{"n": m / 60})
	default:
		return mustText(lang, "push.week.days", map[string]any{"n": m / (24 * 60)})
	}
}

// sitesDown: the sites with an important alert since then, by name.
func sitesDown(a *core.App, since time.Time) []string {
	out := []string{}
	for _, name := range a.Store.AlertNames("site-", "bad", since.Unix()) {
		if !slices.Contains(out, name) {
			out = append(out, name)
		}
	}
	slices.Sort(out)
	return out
}

// WeeklyTick sends the summary when its time has come. A Mac that was off at that time sends it once, as soon as it is back.
func WeeklyTick(a *core.App, now time.Time) {
	c := loadConfig(a)
	if a.Store.Setting(kWeekly, "") != "1" || !c.on() {
		return
	}
	w := core.Local[weeklyState](a, "weekly")
	w.mu.Lock()
	defer w.mu.Unlock()
	day, hour := weeklyAt(a)
	if max(unixSetting(a, kWeeklySent), unixSetting(a, kWeeklyFrom)) >= lastSlot(now, day, hour).Unix() || now.Before(w.next) {
		return
	}
	if weeklySend(a, c, now) != nil {
		w.next = now.Add(weekRetry)
	}
}

var errWeekFull = errors.New("terlalu banyak pesan dalam satu jam")

func weeklySend(a *core.App, c config, now time.Time) error {
	x := ns(a)
	if !x.rateOK(now) {
		return errWeekFull
	}
	title, body := weeklyText(a, c.Lang)
	if err := x.broadcast(a, c, now, title, body, "week"); err != nil {
		return err
	}
	return a.Store.SetSetting(kWeeklySent, strconv.FormatInt(now.Unix(), 10))
}

func weeklyView(a *core.App) map[string]any {
	day, hour := weeklyAt(a)
	return map[string]any{"on": a.Store.Setting(kWeekly, "") == "1", "day": day, "hour": hour, "sent": unixSetting(a, kWeeklySent), "channel": loadConfig(a).on()}
}

// WeeklyGet: GET /api/notify/weekly; ?preview=1 adds the message as it would go out now.
func WeeklyGet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	v := weeklyView(a)
	if r.URL.Query().Get("preview") == "1" {
		v["title"], v["body"] = weeklyText(a, loadConfig(a).Lang)
	}
	core.WriteJSON(w, 200, v)
}

// WeeklySet: POST /api/notify/weekly {on, day, hour}.
func WeeklySet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	var in struct {
		On        *bool
		Day, Hour *int
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.On == nil || in.Day == nil || in.Hour == nil || !weeklyOK(*in.Day, *in.Hour) {
		core.WriteError(w, 400, "isi hari (0-6) dan jam (0-23)")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	v, word := "", "nonaktif"
	if *in.On {
		v, word = "1", "aktif"
	}
	// Turning it on or moving it is not a reason to send one right away.
	err := errors.Join(a.Store.SetSetting(kWeekly, v), a.Store.SetSetting(kWeeklyAt, fmt.Sprintf("%d %d", *in.Day, *in.Hour)), a.Store.SetSetting(kWeeklyFrom, strconv.FormatInt(a.Now().Unix(), 10)))
	if err != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	a.Store.Audit(ss.User, "notify_weekly", word, a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, weeklyView(a))
}

// WeeklySendNow: POST /api/notify/weekly/send. The summary of this moment, outside its schedule.
func WeeklySendNow(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	c := loadConfig(a)
	if !c.on() {
		core.WriteError(w, 400, "nyalakan ntfy atau Telegram dulu")
		return
	}
	err := weeklySend(a, c, a.Now())
	if errors.Is(err, errWeekFull) {
		core.WriteError(w, 429, "terlalu banyak pesan dalam satu jam")
		return
	}
	a.Store.Audit(ss.User, "notify_weekly_send", map[bool]string{true: "ok", false: "gagal"}[err == nil], a.ClientIP(r), a.Now())
	if err != nil {
		core.WriteJSON(w, 200, map[string]any{"ok": false, "error": scrub(scrub(err.Error(), c.Topic), c.Tg.Token)})
		return
	}
	core.WriteJSON(w, 200, map[string]any{"ok": true})
}
