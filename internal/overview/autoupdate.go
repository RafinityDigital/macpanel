package overview

import (
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/updates"
)

// Results of automatic updates -> audit and notifications. The run itself happens in the LaunchAgent of lab, outside the panel, so the panel reads its status
// file on every tick and handles each run exactly once (the number of the last run is kept in the settings).

const kAutoSeen = "auto_update_seen"

// autoAlert: the alert in the panel while installing is on hold after a failure. Local = not sent by NotifyTick (the summary of that run was already sent once
// by AutoUpdateTick, and a reminder every 6 hours about the same thing would only be annoying).
func autoAlert(h *updates.AutoHold) []Alert {
	if h == nil {
		return nil
	}
	detail := "Pemasangan otomatis berhenti sampai Anda memeriksanya di halaman Pembaruan"
	if h.Name != "" {
		detail = h.Name + " gagal diperbarui. " + detail
	}
	code := "autoupdate.failed"
	if h.Name == "" {
		code = "autoupdate.stopped"
	}
	return []Alert{coded(Alert{ID: "autoupdate", Level: "bad", Title: "Pembaruan otomatis gagal", Detail: detail, Link: "#/pembaruan", Local: true}, code, map[string]any{"name": h.Name})}
}

// panelNews: a new version of MacPanel is waiting. The version is part of the ID, so that a later one shows as new to somebody who has read this one. Local: worth
// a line in the panel, not a message on the phone.
const panelNewsCode = "panel.update"

// IsPanelNews: this alert only says that a new version of MacPanel is waiting.
func (x Alert) IsPanelNews() bool { return x.Code == panelNewsCode }

func panelNews(to string) []Alert {
	if to == "" {
		return nil
	}
	return []Alert{coded(Alert{ID: "panel-update-" + to, Level: "warn", Title: "MacPanel " + to + " tersedia", Detail: "Pasang dari halaman Pembaruan. Situs dan database tetap berjalan.", Link: "#/pembaruan/macpanel", Local: true}, panelNewsCode, map[string]any{"version": to})}
}

func namesOf(lang string, in []updates.AutoItem, max int) string {
	out := []string{}
	for i, x := range in {
		if i == max {
			out = append(out, mustText(lang, "push.auto.more", map[string]any{"n": len(in) - max}))
			break
		}
		out = append(out, strings.TrimSpace(x.Name+" "+x.To))
	}
	return strings.Join(out, ", ")
}

// AutoSummary: one message for one run (title, body, level) in the chosen message language.
func AutoSummary(lang string, r *updates.AutoRun) (title, body, level string) {
	parts := []string{}
	say := func(key string, args map[string]any) { parts = append(parts, mustText(lang, "push.auto."+key, args)) }
	if r.Failed != nil {
		say("failed", map[string]any{"name": r.Failed.Name})
	} else if r.Result == "failed" {
		say("stopped", nil)
	}
	if len(r.Installed) > 0 {
		say("installed", map[string]any{"names": namesOf(lang, r.Installed, 6)})
	}
	if r.Why == "backup" {
		say("noBackup", nil)
	}
	if n := len(r.Skipped); n > 0 {
		say("waiting", map[string]any{"n": n})
	}
	body = strings.Join(parts, " ")
	switch {
	case r.Result == "failed":
		return mustText(lang, "push.auto.failed.t", nil), body, "bad"
	case len(r.Installed) > 0:
		return mustText(lang, "push.auto.done.t", map[string]any{"n": len(r.Installed)}), body, "ok"
	}
	return mustText(lang, "push.auto.waiting.t", nil), body, "warn"
}

// AutoUpdateTick records a new run in the audit and sends one summary of it when that is worthwhile and phone notifications are on. The shared rate limit still
// applies; when the message is held back or fails to go out, it is tried again on the next tick while the run is less than a day old.
func AutoUpdateTick(a *core.App, now time.Time) {
	run, _ := updates.ReadAutoState(a.Home)
	if run == nil {
		return
	}
	id := strconv.FormatInt(run.ID, 10) + "@" + strconv.FormatInt(run.At, 10)
	seen := a.Store.Setting(kAutoSeen, "")
	if seen == id {
		return
	}
	if seen != "audit:"+id {
		a.Store.Audit("otomatis", "update_auto_run", run.AuditDetail(), "", now)
		_ = a.Store.SetSetting(kAutoSeen, "audit:"+id)
		updates.ForgetCheck(a)
	}
	if run.Push && now.Unix()-run.Ended < 86400 && !NotifyOnce(a, now, run) {
		return
	}
	_ = a.Store.SetSetting(kAutoSeen, id)
}

// NotifyOnce sends the summary through the notification channel that is set up. True = done (sent, or notifications are off).
func NotifyOnce(a *core.App, now time.Time, run *updates.AutoRun) bool {
	c := loadConfig(a)
	if !c.on() {
		return true
	}
	x := ns(a)
	if !x.rateOK(now) {
		return false
	}
	title, body, level := AutoSummary(c.Lang, run)
	return x.broadcast(a, c, now, title, body, level) == nil
}
