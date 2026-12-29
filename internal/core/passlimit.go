package core

import (
	"strings"
	"sync"
	"time"
)

// PassLimiter limits wrong sudo password attempts per user, so that the panel cannot be used to guess the login password of the Mac. One limiter is shared by
// all features that pass a password to sudo (installing the firewall helper, installing/removing WARP): guessing through another feature gives no extra tries.
type PassLimiter struct {
	mu  sync.Mutex
	bad map[string][]time.Time
	run map[string]int // being tested by sudo, result not known yet
	Max int
	Win time.Duration
}

// SudoPass: the shared limiter for all endpoints that accept a sudo password.
var SudoPass = &PassLimiter{bad: map[string][]time.Time{}, run: map[string]int{}, Max: 5, Win: 10 * time.Minute}

func (l *PassLimiter) recent(user string, now time.Time) []time.Time {
	var keep []time.Time
	for _, t := range l.bad[user] {
		if now.Sub(t) < l.Win {
			keep = append(keep, t)
		}
	}
	l.bad[user] = keep
	return keep
}

// Begin takes one attempt from the allowance BEFORE the password is passed to sudo; attempts that are still running count as well. With Locked and then Fail,
// concurrent requests would all pass the check before the first failure is recorded. false = locked; when true, finish with End.
func (l *PassLimiter) Begin(user string, now time.Time) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	if len(l.recent(user, now))+l.run[user] >= l.Max {
		return false
	}
	l.run[user]++
	return true
}

// End gives back the attempt taken by Begin. bad = sudo rejected that password.
func (l *PassLimiter) End(user string, now time.Time, bad bool) {
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.run[user]--; l.run[user] <= 0 {
		delete(l.run, user)
	}
	if bad {
		l.bad[user] = append(l.recent(user, now), now)
	}
}

// Locked: true when the user has reached the limit within the time window.
func (l *PassLimiter) Locked(user string, now time.Time) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	return len(l.recent(user, now))+l.run[user] >= l.Max
}

// Fail records one wrong attempt.
func (l *PassLimiter) Fail(user string, now time.Time) {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.bad[user] = append(l.recent(user, now), now)
}

// Reset clears the count of one user (after a success).
func (l *PassLimiter) Reset(user string) {
	l.mu.Lock()
	defer l.mu.Unlock()
	delete(l.bad, user)
}

// ResetAll clears all counts (used by tests; the state is global per process).
func (l *PassLimiter) ResetAll() {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.bad, l.run = map[string][]time.Time{}, map[string]int{}
}

// ValidPassword: not a validation of what the password contains, only safe limits before it is sent to sudo (one line, no NUL, not empty, at most 256).
func ValidPassword(p string) bool {
	return p != "" && len(p) <= 256 && !strings.ContainsAny(p, "\n\r\x00")
}

// ExitBadPassword: the exit code of `macpanel ... --password-stdin` when the sudo password is wrong.
const ExitBadPassword = 3
