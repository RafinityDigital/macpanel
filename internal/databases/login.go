package databases

import (
	"net/http"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// loginLimits: wrong passwords per engine, whoever sends them. Counted per account, an admin could make another account and go on guessing.
func loginLimits(engine string) []store.Limit {
	return []store.Limit{{Key: "dbroot:" + engine, Max: core.MaxPerUser}}
}

// DBRootLogin: POST /api/dbroot/{engine}/login {password}. For a password that was changed outside the panel: the CLI tries it on the server and only then stores
// it, and the password on the server stays as it is. The audit trail says that it was tried and how it ended, never what was sent.
func DBRootLogin(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AdminOnly(w, ss) {
		return
	}
	engine := r.PathValue("engine")
	if !ValidEngine(engine) {
		core.WriteError(w, 400, "engine tidak valid")
		return
	}
	var in struct{ Password string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !core.ValidPassword(in.Password) {
		core.WriteError(w, 400, "password tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	audit := func(status string) {
		a.Store.Audit(ss.User, "dbroot_login", engine+" -> "+status, a.ClientIP(r), a.Now())
	}
	at, ok := a.BeginAttempt(loginLimits(engine))
	if !ok {
		a.AuditLocked(ss.User, "dbroot_login", engine+" -> gagal", a.ClientIP(r))
		core.TooMany(w)
		return
	}
	defer at.Done()
	if !a.LockOr409(w) {
		return
	}
	defer a.Mu.Unlock()
	res := a.RunLabHiding([]string{"db", "login", engine, "--password-stdin"}, in.Password+"\n", []string{in.Password})
	audit(core.StatusOf(res))
	switch res.Code {
	case 0:
		a.MutGen.Add(1) // what could not be read with the old password is read again
		core.WriteJSON(w, 200, map[string]any{"ok": true})
	case core.ExitBadPassword:
		at.Fail()
		core.WriteError(w, 422, engineName[engine]+" menolak kata sandi ini. Tidak ada yang berubah")
	default:
		msg := loginWhy(res.Out)
		if msg == "" {
			msg = "kata sandi " + engineName[engine] + " tidak bisa diperiksa sekarang; coba lagi nanti"
		}
		core.WriteError(w, 422, msg)
	}
}

// loginWhy: the reason that lab gave, "" when there is none that can be shown. A text in which something had to be masked is not shown either: the password can be a
// word such as "root", and then the gaps tell what it is.
func loginWhy(out string) string {
	msg, ours := core.CutName(out)
	if !ours || len(msg) > 300 || strings.Contains(msg, "[disamarkan]") {
		return ""
	}
	return msg
}
