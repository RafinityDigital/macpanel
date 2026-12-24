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

// startSession membuat sesi baru beserta metadata (User-Agent, IP) untuk daftar Sesi aktif di halaman Keamanan.
func startSession(a *core.App, r *http.Request, uid int64, stage, ip string) (string, *store.Session) {
	tok, ss := a.Store.NewSession(uid, stage, a.Now())
	a.Store.SetSessionMeta(ss.ID, r.UserAgent(), ip)
	return tok, ss
}

// loginDone mencatat IP login (untuk peringatan perangkat baru, sekali per perangkat) lalu menulis audit login
// berhasil. Urutan penting: NoteLogin membaca riwayat audit sebelum baris login ini ada.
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
	Device   string `json:"device"` // nama perangkat tailnet; "" bila IP bukan perangkat tailnet yang dikenal
	Created  int64  `json:"created"`
	LastSeen int64  `json:"last_seen"`
	Expires  int64  `json:"expires"`
	Current  bool   `json:"current"`
}

// Sessions: sesi login yang masih hidup milik akun ini.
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

// SessionIdle mengubah lama tanpa sentuhan sebelum sesi berakhir. Berlaku untuk semua akun dan langsung untuk sesi yang sedang berjalan.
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

// SessionRevoke mengeluarkan satu sesi lain milik akun ini. Sesi yang sedang dipakai keluar lewat tombol Keluar biasa.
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

// SessionRevokeOthers mengeluarkan semua sesi akun ini kecuali sesi yang sedang dipakai.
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

// tailnetIfNeeded membaca daftar perangkat tailnet hanya bila ada IP tailnet yang perlu dinamai
// (membaca daftar menjalankan lab; IP loopback/LAN tidak butuh).
func tailnetIfNeeded(a *core.App, ips func(yield func(string))) core.TailnetSnap {
	need := false
	ips(func(ip string) { need = need || core.IsTailnetIP(ip) })
	if !need {
		return core.TailnetSnap{}
	}
	return core.Tailnet(a)
}

// LoginDays: rentang riwayat login yang ditampilkan.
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

// LoginHistory: riwayat login 90 hari terakhir dari jejak audit. Admin melihat semua akun (termasuk nama yang
// dicoba tetapi tidak ada); akun lain hanya melihat miliknya.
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
	if ss.Role != "admin" {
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
	core.WriteJSON(w, 200, map[string]any{"rows": rows, "next": pg.Next, "total": pg.Total, "days": LoginDays, "all_users": ss.Role == "admin"})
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

// NewLogins: login dari perangkat atau IP yang belum pernah dipakai akun itu (24 jam terakhir, belum ditandai dikenali).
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

// NewLoginAck menandai login baru sebagai dikenali (peringatannya hilang). Admin boleh untuk akun mana pun.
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
