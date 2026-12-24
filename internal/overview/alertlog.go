package overview

import (
	"encoding/json"
	"net/http"
	"strconv"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// alertView: peringatan aktif menurut pengguna yang meminta.
type alertView struct {
	Alert
	Since int64 `json:"since"`
	Read  bool  `json:"read"`
}

// trackAlerts mencatat daftar yang baru dihitung ke riwayat.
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

// AlertsRead: POST /api/alerts/read {id}. id kosong = semua peringatan aktif. Hanya tanda untuk pengguna ini; peringatannya tetap ada.
func AlertsRead(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ ID string }
	if !core.DecodeJSON(w, r, &in) || !core.HumanOnly(w, ss) {
		return
	}
	a.Store.ReadAlerts(ss.UserID, in.ID)
	core.WriteJSON(w, 200, map[string]any{"ok": true})
}

// AlertsHistory: GET /api/alerts/history. Kejadian 30 hari terakhir, termasuk yang masih aktif (ended 0).
func AlertsHistory(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.WriteJSON(w, 200, map[string]any{"events": a.Store.AlertHistory()})
}

// AlertsHistoryClear: POST /api/alerts/history/clear. Menghapus yang sudah selesai saja.
func AlertsHistoryClear(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) || !a.RequireStepUp(w, ss) {
		return
	}
	n := a.Store.ClearAlertHistory()
	a.Store.Audit(ss.User, "alerts_clear", strconv.FormatInt(n, 10), a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"ok": true, "removed": n})
}
