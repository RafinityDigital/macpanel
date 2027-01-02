package auth

import (
	"net/http"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/crypto"
	"github.com/RafinityDigital/macpanel/internal/store"
)

func MyPassword(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Current, New string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	ip := a.ClientIP(r)
	at, ok := a.BeginAttempt(core.SessionLimits(ss.User))
	if !ok {
		core.TooMany(w)
		return
	}
	defer at.Done()
	u := a.Store.GetUser(ss.User)
	if u == nil || len(in.Current) > 256 || !crypto.VerifyPassword(u.PassHash, in.Current) {
		at.Fail()
		a.Store.Audit(ss.User, "password_change_fail", "", ip, a.Now())
		core.WriteError(w, 400, "kata sandi saat ini salah")
		return
	}
	if len(in.New) < 12 || len(in.New) > 256 || strings.EqualFold(in.New, ss.User) || in.New == in.Current {
		core.WriteError(w, 400, "kata sandi baru minimal 12 karakter, berbeda dari yang lama dan dari nama pengguna")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	if err := a.Store.SetPassword(u.ID, crypto.HashPassword(in.New), ss.ID); err != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	a.Store.Audit(ss.User, "password_change", "sesi lain dicabut", ip, a.Now())
	core.WriteJSON(w, 200, map[string]any{"ok": true})
}

func Login(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	var in struct{ Name, Password string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	name, ip := strings.ToLower(strings.TrimSpace(in.Name)), a.ClientIP(r)
	if len(name) > 40 || len(in.Password) > 256 {
		core.WriteError(w, 401, "login gagal")
		return
	}
	u := a.Store.GetUser(name)
	limits := core.LoginLimits(name, ip)
	if c, err := r.Cookie(store.TrustCookie); err == nil && u != nil && !u.Disabled { // one that is off is answered like a name that does not exist, also in how often
		if id := a.Store.TrustedID(c.Value, u.ID, a.Now()); id != 0 {
			limits = core.DeviceLimits(id)
		}
	}
	at, ok := a.BeginAttempt(limits)
	if !ok {
		a.AuditLocked(name, "login_locked", core.UADetail(r.UserAgent()), ip)
		core.TooMany(w)
		return
	}
	defer at.Done()
	ok = false
	if u != nil && !u.Disabled {
		ok = crypto.VerifyPassword(u.PassHash, in.Password)
	} else {
		crypto.VerifyPassword(a.Dummy, in.Password) // keep the response time the same
	}
	if !ok {
		at.Fail()
		a.Store.Audit(name, "login_fail", core.UADetail(r.UserAgent()), ip, a.Now())
		core.WriteError(w, 401, "login gagal")
		return
	}
	if !u.TOTPOn {
		tok, full := startSession(a, r, u.ID, "full", ip)
		a.SetCookie(w, tok, int(store.AbsTTL.Seconds()))
		at.ClearLogin(name, ip)
		loginDone(a, r, name, "login_ok_no2fa", ip)
		core.WriteJSON(w, 200, map[string]any{"ok": true, "no2fa": true, "csrf": full.CSRF})
		return
	}
	if c, err := r.Cookie(store.TrustCookie); err == nil {
		if nt, ok := a.Store.UseTrusted(c.Value, u.ID, a.Now()); ok {
			tok, full := startSession(a, r, u.ID, "full", ip)
			a.SetCookie(w, tok, int(store.AbsTTL.Seconds()))
			setTrust(a, w, nt, int(store.TrustTTL.Seconds()))
			at.ClearLogin(name, ip)
			loginDone(a, r, name, "login_trusted", ip)
			core.WriteJSON(w, 200, map[string]any{"ok": true, "trusted": true, "csrf": full.CSRF})
			return
		}
	}
	tok, ss := startSession(a, r, u.ID, "pwd", ip)
	a.SetCookie(w, tok, int(store.PwdTTL.Seconds()))
	a.Store.Audit(name, store.LoginPwdAction, core.UADetail(r.UserAgent()), ip, a.Now())
	core.WriteJSON(w, 200, map[string]any{"need_totp": true, "csrf": ss.CSRF})
}

// verifyCode checks a TOTP or recovery code for the user of the session. A failure counts as an attempt.
func verifyCode(a *core.App, ss *store.Session, code, ip string) bool {
	u := a.Store.GetUser(ss.User)
	if u == nil {
		return false
	}
	code = strings.TrimSpace(code)
	if len(code) == 6 {
		secret, err := crypto.Open(a.Key, u.TOTPEnc)
		if err != nil {
			return false
		}
		step, ok := crypto.VerifyTOTP(secret, code, a.Now(), u.TOTPLast)
		return ok && a.Store.UseTOTPStep(u.ID, step)
	}
	return len(code) == 11 && a.Store.UseRecovery(u.ID, code)
}

func TOTP(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Code  string
		Trust bool
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	ip := a.ClientIP(r)
	at, ok := a.BeginAttempt(core.TOTPLimits(ss.User))
	if !ok {
		a.AuditLocked(ss.User, "totp_locked", core.UADetail(r.UserAgent()), ip)
		core.TooMany(w)
		return
	}
	defer at.Done()
	if !verifyCode(a, ss, in.Code, ip) {
		at.Fail()
		a.Store.Audit(ss.User, "totp_fail", core.UADetail(r.UserAgent()), ip, a.Now())
		core.WriteError(w, 401, "kode salah")
		return
	}
	a.Store.DelSession(ss.ID)
	tok, full := startSession(a, r, ss.UserID, "full", ip) // new session: the id changes after moving up a stage
	at.ClearLogin(ss.User, ip)
	a.SetCookie(w, tok, int(store.AbsTTL.Seconds()))
	loginDone(a, r, ss.User, "login_ok", ip)
	if in.Trust {
		setTrust(a, w, a.Store.AddTrusted(ss.UserID, DeviceLabel(r.UserAgent()), a.Now()), int(store.TrustTTL.Seconds()))
		a.Store.Audit(ss.User, store.TrustAddAction, "", ip, a.Now())
	}
	core.WriteJSON(w, 200, map[string]any{"ok": true, "csrf": full.CSRF})
}

func Logout(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	a.Store.DelSession(ss.ID)
	a.SetCookie(w, "", -1)
	a.Store.Audit(ss.User, "logout", core.UADetail(r.UserAgent()), a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]bool{"ok": true})
}

func StepUp(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Password string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	ip := a.ClientIP(r)
	at, ok := a.BeginAttempt(core.SessionLimits(ss.User))
	if !ok {
		core.TooMany(w)
		return
	}
	defer at.Done()
	u := a.Store.GetUser(ss.User)
	if u == nil || u.Disabled || len(in.Password) > 256 || !crypto.VerifyPassword(u.PassHash, in.Password) {
		at.Fail()
		a.Store.Audit(ss.User, "stepup_fail", "", ip, a.Now())
		core.WriteError(w, 400, "kata sandi salah") // 400 (not 401) so that the UI does not sign the session out
		return
	}
	a.Store.SetStepUp(ss.ID, a.Now().Add(store.StepupTTL))
	a.Store.Audit(ss.User, "stepup_ok", "", ip, a.Now())
	core.WriteJSON(w, 200, map[string]any{"ok": true, "valid_seconds": int(store.StepupTTL.Seconds())})
}

func Me(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	dn, av := a.Store.Profile(ss.User)
	core.WriteJSON(w, 200, map[string]any{"user": ss.User, "csrf": ss.CSRF, "stepup": ss.StepUp > a.Now().Unix(), "role": ss.Role, "role_name": ss.RoleName, "role_seed": ss.RoleSeed, "rights": ss.Rights, "tld": a.TLD, "via": ss.Via, "scope": ss.Scope, "must_change": ss.MustChange, "display_name": dn, "avatar": av, "lang": a.Store.Lang(ss.User)})
}

// Audit: GET /api/audit. Sign-ins of others are only for who may see them (core.SeesAllLogins).
func Audit(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	p, ok := core.PageParams(w, r)
	if !ok {
		return
	}
	var pg store.Page[store.AuditRow]
	var err error
	if core.SeesAllLogins(ss) {
		pg, err = a.Store.AuditPage(p)
	} else {
		pg, err = a.Store.AuditPageFor(ss.User, p)
	}
	if err != nil {
		core.WriteError(w, 500, "gagal membaca audit")
		return
	}
	core.WriteJSON(w, 200, pg)
}
