package core

import (
	"strconv"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// Attempt counters are split by who is guessing, so that the lockout does not become a tool for locking the owner out:
//   - login from an unknown device: per account+IP pair, per account (all IPs, looser), and per IP;
//   - login from a trusted device: per device, so guesses by others do not block it;
//   - 2FA code: per account from all IPs. Whoever guesses it already has the password, and the code has only 6 digits, so the limit stays strict;
//   - session holder (step-up, password change, 2FA): per account, separate from login.

// LoginLimits: the name here is free input from the client, so each kind of key has its own prefix. With the same prefix, the name "admin|<IP of the owner>"
// would produce the key of the owner, and 5 guesses would lock the owner out.
func LoginLimits(name, ip string) []store.Limit {
	return []store.Limit{{Key: "u:" + name + "|" + ip, Max: MaxPerUser}, {Key: "ua:" + name, Max: MaxPerUserAll}, {Key: "ip:" + ip, Max: MaxPerIP}}
}

func DeviceLimits(id int64) []store.Limit {
	return []store.Limit{{Key: "d:" + strconv.FormatInt(id, 10), Max: MaxPerUser}}
}

func TOTPLimits(name string) []store.Limit { return []store.Limit{{Key: "t:" + name, Max: MaxPerUser}} }

func SessionLimits(name string) []store.Limit {
	return []store.Limit{{Key: "s:" + name, Max: MaxPerUser}}
}

// Attempt: the allowance for one attempt at guessing a secret (password, 2FA code).
type Attempt struct {
	a      *App
	ids    []int64
	failed bool
}

// BeginAttempt takes the allowance BEFORE the secret is checked; attempts in progress count as well. Checking the lock and recording the failure afterward are
// two steps: concurrent requests would all pass before any failure is recorded, so the limit would not apply to guesses sent at the same time. ok=false means
// locked.
//
// Usage: `at, ok := a.BeginAttempt(...)`, `defer at.Done()`, then `at.Fail()` exactly where the guess turns out to be wrong.
func (a *App) BeginAttempt(limits []store.Limit) (*Attempt, bool) {
	now := a.Now()
	ids, ok := a.Store.TakeAttempts(limits, now.Add(-LockWindow), now)
	if !ok {
		return nil, false
	}
	return &Attempt{a: a, ids: ids}, true
}

// Fail: the guess was wrong; its allowance stays used until the lockout window has passed.
func (t *Attempt) Fail() { t.failed = true }

// Done gives back the allowance of an attempt that did not fail (the secret was right, or the request was rejected before the secret was checked).
func (t *Attempt) Done() {
	if !t.failed {
		t.a.Store.ReturnAttempts(t.ids)
		t.ids = nil // may be called twice; the id of a deleted row can be reused by another attempt
	}
}

// ClearLogin deletes the failure counts of the account owner after a successful login. The counts per account (all IPs) and per IP stay: both also limit others
// who are guessing the same account.
func (t *Attempt) ClearLogin(name, ip string) {
	t.Done()
	t.a.Store.ClearAttempts("u:" + name + "|" + ip)
	t.a.Store.ClearAttempts("t:" + name)
}

// AuditLocked records a rejection caused by a lockout, at most MaxPerUser rows per IP per window. A rejection uses no allowance at all, so without this limit a
// client without an account could write as many audit rows as the requests it sends.
func (a *App) AuditLocked(name, action, detail, ip string) {
	now := a.Now()
	if _, ok := a.Store.TakeAttempts([]store.Limit{{Key: "log:" + ip, Max: MaxPerUser}}, now.Add(-LockWindow), now); ok {
		a.Store.Audit(name, action, detail, ip, now)
	}
}

// RejectHook records one invalid webhook from ip; false = the limit is exceeded, so answer 429 and write nothing to the audit trail. Separate from the login
// counts: through a tunnel that does not give the real address, all senders on the internet seem to come from 127.0.0.1.
func (a *App) RejectHook(ip string) bool {
	now := a.Now()
	_, ok := a.Store.TakeAttempts([]store.Limit{{Key: "hook:" + ip, Max: MaxPerUser}}, now.Add(-LockWindow), now)
	return ok
}
