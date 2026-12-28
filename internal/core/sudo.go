package core

import (
	"net/http"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// RunSudo: the shared part of all actions that need the sudo password (WARP, encrypted DNS, local domain): password validation, step-up, the attempt limiter,
// and the password through stdin (never through arguments or the environment).
func (a *App) RunSudo(w http.ResponseWriter, r *http.Request, ss *store.Session, audit string, args []string, password string, timeout time.Duration) {
	if !ValidPassword(password) {
		WriteError(w, 400, "password tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	if !SudoPass.Begin(ss.User, a.Now()) {
		a.Store.Audit(ss.User, audit, "diblokir sementara: terlalu banyak kata sandi salah", a.ClientIP(r), a.Now())
		WriteError(w, 429, "terlalu banyak kata sandi salah; coba lagi dalam 10 menit")
		return
	}
	res := a.RunLabTimeout(args, password+"\n", timeout)
	SudoPass.End(ss.User, a.Now(), res.Code == ExitBadPassword)
	res.Out = strings.ReplaceAll(res.Out, password, "[disembunyikan]")
	if res.Code == ExitBadPassword {
		a.Store.Audit(ss.User, audit, "kata sandi salah", a.ClientIP(r), a.Now())
		WriteError(w, 403, "kata sandi salah")
		return
	}
	if res.Code == 0 { // only a successful action proves that the password is right; an error or a timeout can happen before sudo checks it
		SudoPass.Reset(ss.User)
	}
	a.Record(w, ss, a.ClientIP(r), audit, "-", res)
}
