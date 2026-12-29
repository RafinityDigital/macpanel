package menubar

import (
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/overview"
	"github.com/RafinityDigital/macpanel/internal/sites"
	"github.com/RafinityDigital/macpanel/internal/store"
	"github.com/RafinityDigital/macpanel/internal/system"
	"github.com/RafinityDigital/macpanel/internal/updates"
	"github.com/RafinityDigital/macpanel/internal/version"
)

// API is the shape of the summary. It goes up only when an app of an older version could read the new one wrongly; a new field does not need it.
const API = 1

// staleAfter: alerts that were computed longer ago than this (seconds) say nothing about now.
const staleAfter = 300

// Summary: what is not known is null or "unknown", never 0 or "none".
type Summary struct {
	API     int     `json:"api"`
	Version string  `json:"version"`
	TLD     string  `json:"tld"`
	Now     int64   `json:"now"`
	Checked int64   `json:"checked"` // when the alerts were computed, 0 = not yet
	Known   bool    `json:"known"`   // the alerts are recent enough to be believed
	Alerts  []Alert `json:"alerts"`
	Over    string  `json:"over"` // the body of the message for an alert that has ended
	Sites   []Site  `json:"sites"`
	Mem     *int    `json:"mem"`
	Disk    *int    `json:"disk"`
	Backup  Backup  `json:"backup"`
	Update  Update  `json:"update"`
}

type Alert struct {
	ID     string `json:"id"`
	Level  string `json:"level"` // bad | warn
	Title  string `json:"title"`
	Detail string `json:"detail"`
	Link   string `json:"link"` // a page of the panel, "#/..."
	Over   string `json:"over"` // the title of the message for when it has ended
}

// Site: State is up, down, docker (waits for Docker), paused, maint or unknown. The app makes the address itself, from the name and the suffix.
type Site struct {
	Name  string `json:"name"`
	State string `json:"state"`
}

type Backup struct {
	State string `json:"state"` // ok | none | unknown
	At    int64  `json:"at"`
}

type Update struct {
	Known bool   `json:"known"`
	To    string `json:"to"` // the version that can be installed, "" = none
}

// Read puts the summary together from the caches that the pages of the panel use. Nothing here starts a check of its own.
func Read(a *core.App, lang string) Summary {
	now := a.Now().Unix()
	list, at := overview.KnownAlerts(a)
	s := Summary{API: API, Version: version.Version, TLD: a.TLD, Now: now, Alerts: []Alert{}, Over: overview.SayRecovered(lang), Backup: Backup{State: "unknown"}}
	if !at.IsZero() {
		s.Checked = at.Unix()
		s.Known = now-s.Checked <= staleAfter
	}
	waiting := map[string]bool{}
	for _, x := range list {
		if x.IsPanelNews() { // has a line of its own in the menu
			continue
		}
		if name, ok := strings.CutPrefix(x.ID, "site-"); ok && x.Code == "site.docker" {
			waiting[name] = true
		}
		title, detail, over := overview.Say(lang, x)
		s.Alerts = append(s.Alerts, Alert{ID: x.ID, Level: x.Level, Title: plain(a, title), Detail: plain(a, detail), Link: x.Link, Over: plain(a, over)})
	}
	s.Sites = siteStates(a, waiting)
	si := system.CachedSystemInfo(a)
	if si.SampleAt != 0 && si.Mem > 0 {
		s.Mem = percent(si.Mem)
	}
	if si.DiskTotal > 0 {
		s.Disk = percent(100 * (1 - float64(si.DiskFree)/float64(si.DiskTotal)))
	}
	switch {
	case si.BackupUnknown:
	case si.Backup == nil:
		s.Backup.State = "none"
	default:
		s.Backup = Backup{State: "ok", At: si.Backup.At}
	}
	s.Update = Update{Known: updates.NewsKnown(a), To: updates.NewPanelVersion(a)}
	return s
}

func percent(v float64) *int {
	n := int(v + 0.5)
	return &n
}

// plain: an alert can carry the output of another tool. Secrets and the home folder do not belong in a menu or a notification.
func plain(a *core.App, s string) string {
	return core.Scrub(strings.ReplaceAll(store.Clean(s, 400), a.Home, "~"))
}

// siteStates: the sites that the user made, with the state that the Website page and the alerts give them.
func siteStates(a *core.App, waiting map[string]bool) []Site {
	rows, seen := sites.LastRows(a)
	out := []Site{}
	for _, r := range rows {
		if r.System || r.Copy != nil { // a copy is not checked, so there is no state to show
			continue
		}
		state := "up"
		switch {
		case !r.Enabled:
			state = "paused"
		case r.Maint:
			state = "maint"
		case !seen[r.Name]:
			state = "unknown"
		case waiting[r.Name]:
			state = "docker"
		case r.Failing(true):
			state = "down"
		}
		out = append(out, Site{Name: r.Name, State: state})
	}
	return out
}
