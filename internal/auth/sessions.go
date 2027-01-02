package auth

import (
	"fmt"
	"net/http"
	"slices"
	"strconv"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// startSession creates a new session with its metadata (User-Agent, IP) for the Active sessions list on the Security page.
func startSession(a *core.App, r *http.Request, uid int64, stage, ip string) (string, *store.Session) {
	tok, ss := a.Store.NewSession(uid, stage, a.Now())
	a.Store.SetSessionMeta(ss.ID, r.UserAgent(), ip)
	return tok, ss
}

// loginDone records the IP of the login (for the new device alert, once per device), then writes the audit entry of the successful login. The order matters:
// NoteLogin reads the audit history before the row of this login exists.
func loginDone(a *core.App, r *http.Request, name, action, ip string) {
	ua := core.UADetail(r.UserAgent())
	a.Store.NoteLogin(name, ip, ua, a.Now())
	a.Store.Audit(name, action, ua, ip, a.Now())
}

type sessionView struct {
	ID       int64  `json:"id"`
	Browser  string `json:"browser"`
	OS       string `json:"os"`
	IP       string `json:"ip"`
	Device   string `json:"device"` // name of the tailnet device; "" when the IP is not a known tailnet device
	Created  int64  `json:"created"`
	LastSeen int64  `json:"last_seen"`
	Expires  int64  `json:"expires"`
	Current  bool   `json:"current"`
}

// Sessions: the login sessions of this account that are still alive.
func Sessions(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.HumanOnly(w, ss) {
		return
	}
	rows := a.Store.LiveSessions(ss.UserID, a.Now())
	tn := tailnetIfNeeded(a, func(yield func(string)) {
		for _, x := range rows {
			yield(x.IP)
		}
	})
	out := make([]sessionView, 0, len(rows))
	for _, x := range rows {
		b, o := core.UAInfo(x.UA)
		out = append(out, sessionView{ID: x.ID, Browser: b, OS: o, IP: x.IP, Device: tn.NameOf(x.IP), Created: x.Created, LastSeen: x.LastSeen, Expires: x.Expires, Current: x.Key == ss.ID})
	}
	core.WriteJSON(w, 200, map[string]any{"sessions": out, "tailnet_error": nullable(tn.Err), "idle_minutes": int(ss.Idle.Minutes()), "idle_choices": store.IdleChoices})
}

// SessionIdle changes how long a session may stay idle before it ends. It applies to all accounts, and at once to sessions that are already running.
func SessionIdle(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	var in struct {
		Minutes int `json:"minutes"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !slices.Contains(store.IdleChoices, in.Minutes) {
		core.WriteError(w, 400, store.ErrIdleChoice.Error())
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	if err := a.Store.SetIdleTTL(in.Minutes, a.Now()); err != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	a.Store.Audit(ss.User, "session_idle", fmt.Sprintf("%d -> %d menit", int(ss.Idle.Minutes()), in.Minutes), a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"ok": true, "idle_minutes": in.Minutes})
}

// SessionRevoke signs out one other session of this account. The session in use is signed out with the normal Sign out button.
func SessionRevoke(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.HumanOnly(w, ss) {
		return
	}
	var in struct {
		ID int64 `json:"id"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.ID < 1 {
		core.WriteError(w, 400, "sesi tidak valid")
		return
	}
	for _, x := range a.Store.LiveSessions(ss.UserID, a.Now()) {
		if x.ID == in.ID && x.Key == ss.ID {
			core.WriteError(w, 400, "sesi ini sedang Anda pakai; gunakan Keluar")
			return
		}
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	row, ok := a.Store.RevokeSession(ss.UserID, in.ID, ss.ID)
	if !ok {
		core.WriteError(w, 404, "sesi tidak ditemukan atau sudah berakhir")
		return
	}
	b, o := core.UAInfo(row.UA)
	a.Store.Audit(ss.User, "session_revoke", sessionDesc(b, o, row.IP), a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]bool{"ok": true})
}

// SessionRevokeOthers signs out all sessions of this account except the one in use.
func SessionRevokeOthers(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.HumanOnly(w, ss) {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	n, err := a.Store.RevokeOtherSessions(ss.UserID, ss.ID, a.Now())
	if err != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	a.Store.Audit(ss.User, "session_revoke_others", strconv.Itoa(n)+" sesi", a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"ok": true, "revoked": n})
}

func sessionDesc(browser, os, ip string) string {
	d := browser
	if os != "" {
		if d != "" {
			d += " di "
		}
		d += os
	}
	if d == "" {
		d = "perangkat tidak dikenal"
	}
	return d + ", " + ip
}

func nullable(s string) *string {
	if s == "" {
		return nil
	}
	return &s
}

// tailnetIfNeeded reads the tailnet device list only when there is a tailnet IP to name (reading the list runs lab; loopback/LAN IPs do not need it).
func tailnetIfNeeded(a *core.App, ips func(yield func(string))) core.TailnetSnap {
	need := false
	ips(func(ip string) { need = need || core.IsTailnetIP(ip) })
	if !need {
		return core.TailnetSnap{}
	}
	return core.Tailnet(a)
}

// LoginDays: how many days of login history are shown.
const LoginDays = 90

type loginView struct {
	ID      int64  `json:"id"`
	At      int64  `json:"at"`
	User    string `json:"user"`
	Result  string `json:"result"` // ok | ok_no2fa | trusted | fail_password | fail_totp | locked | logout
	Browser string `json:"browser"`
	OS      string `json:"os"`
	IP      string `json:"ip"`
	Device  string `json:"device"`
}

var loginResult = map[string]string{"login_ok": "ok", "login_ok_no2fa": "ok_no2fa", "login_trusted": "trusted", "login_fail": "fail_password", "totp_fail": "fail_totp", "login_locked": "locked", "totp_locked": "locked", "logout": "logout"}

// LoginHistory: the login history of the last 90 days from the audit trail. An admin, and a role with that right, sees all accounts (including names that were
// tried but do not exist); other accounts see only their own.
func LoginHistory(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.HumanOnly(w, ss) {
		return
	}
	p, ok := core.PageParams(w, r)
	if !ok {
		return
	}
	res := r.URL.Query().Get("result")
	if res == "all" {
		res = ""
	}
	if store.LoginActions(res) == nil {
		core.WriteError(w, 400, "filter hasil tidak dikenal")
		return
	}
	req := store.LoginReq{Limit: p.Limit, Cursor: p.Cursor, Result: res, Since: a.Now().Add(-LoginDays * 24 * time.Hour).Unix()}
	all := core.SeesAllLogins(ss)
	if !all {
		req.User = ss.User
	}
	pg, err := a.Store.LoginPage(req)
	if err != nil {
		core.WriteError(w, 500, "gagal membaca riwayat login")
		return
	}
	tn := tailnetIfNeeded(a, func(yield func(string)) {
		for _, x := range pg.Rows {
			yield(x.IP)
		}
	})
	rows := make([]loginView, 0, len(pg.Rows))
	for _, x := range pg.Rows {
		b, o := core.ParseUADetail(x.Detail)
		rows = append(rows, loginView{ID: x.ID, At: x.At, User: x.User, Result: loginResult[x.Action], Browser: b, OS: o, IP: x.IP, Device: tn.NameOf(x.IP)})
	}
	core.WriteJSON(w, 200, map[string]any{"rows": rows, "next": pg.Next, "total": pg.Total, "days": LoginDays, "all_users": all})
}

type newLoginView struct {
	ID      int64  `json:"id"`
	At      int64  `json:"at"`
	User    string `json:"user"`
	IP      string `json:"ip"`
	Device  string `json:"device"`
	Browser string `json:"browser"`
	OS      string `json:"os"`
}

// NewLogins: logins from a device or IP that the account has never used before (last 24 hours, not yet marked as recognized).
func NewLogins(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.HumanOnly(w, ss) {
		return
	}
	user := ss.User
	if ss.Role == "admin" {
		user = ""
	}
	list := a.Store.NewLogins(a.Now().Add(-store.LoginNewWindow).Unix(), user)
	tn := tailnetIfNeeded(a, func(yield func(string)) {
		for _, x := range list {
			yield(x.IP)
		}
	})
	out := make([]newLoginView, 0, len(list))
	for _, x := range list {
		b, o := core.ParseUADetail(x.UA)
		out = append(out, newLoginView{ID: x.ID, At: x.At, User: x.User, IP: x.IP, Device: tn.NameOf(x.IP), Browser: b, OS: o})
	}
	core.WriteJSON(w, 200, map[string]any{"rows": out})
}

// NewLoginAck marks a new login as recognized (its alert goes away). An admin may do this for any account.
func NewLoginAck(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.HumanOnly(w, ss) {
		return
	}
	var in struct {
		ID int64 `json:"id"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	user := ss.User
	if ss.Role == "admin" {
		user = ""
	}
	if in.ID < 1 || !a.Store.AckNewLogin(in.ID, user) {
		core.WriteError(w, 404, "catatan tidak ditemukan")
		return
	}
	a.Store.Audit(ss.User, "login_new_ack", strconv.FormatInt(in.ID, 10), a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]bool{"ok": true})
}
