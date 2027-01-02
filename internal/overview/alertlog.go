package overview

import (
	"encoding/json"
	"net/http"
	"strconv"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// alertView: an active alert as seen by the user who asks.
type alertView struct {
	Alert
	Since int64 `json:"since"`
	Read  bool  `json:"read"`
}

// trackAlerts records the freshly computed list in the history.
func trackAlerts(a *core.App, list []Alert) {
	now := make([]store.AlertNow, 0, len(list))
	for _, x := range list {
		b, err := json.Marshal(x)
		if err != nil {
			continue
		}
		now = append(now, store.AlertNow{ID: x.ID, Level: x.Level, Body: string(b)})
	}
	a.Store.TrackAlerts(a.Now().Unix(), now)
}

func viewAlerts(a *core.App, list []Alert, user int64) []alertView {
	marks := a.Store.AlertMarks(user)
	out := make([]alertView, 0, len(list))
	for _, x := range list {
		m := marks[x.ID]
		out = append(out, alertView{Alert: x, Since: m.Since, Read: m.Read})
	}
	return out
}

// AlertsRead: POST /api/alerts/read {id}. An empty id = all active alerts. It is a mark for this user: the UI takes the alert out of the bell and the Overview.
func AlertsRead(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ ID string }
	if !core.DecodeJSON(w, r, &in) || !core.HumanOnly(w, ss) {
		return
	}
	a.Store.ReadAlerts(ss.UserID, in.ID)
	core.WriteJSON(w, 200, map[string]any{"ok": true})
}

// AlertsHistory: GET /api/alerts/history. Events of the last 30 days, including the ones that are still active (ended 0).
func AlertsHistory(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	events := a.Store.AlertHistoryFor(ss.User)
	if core.SeesAllLogins(ss) {
		events = a.Store.AlertHistory()
	}
	core.WriteJSON(w, 200, map[string]any{"events": events})
}

// AlertsHistoryClear: POST /api/alerts/history/clear. Removes only the ones that have ended.
func AlertsHistoryClear(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) || !a.RequireStepUp(w, ss) {
		return
	}
	n := a.Store.ClearAlertHistory()
	a.Store.Audit(ss.User, "alerts_clear", strconv.FormatInt(n, 10), a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"ok": true, "removed": n})
}
