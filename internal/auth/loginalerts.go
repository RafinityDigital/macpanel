package auth

import (
	"fmt"
	"strconv"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Login alerts for the alert system (navbar and notifications). The thresholds are here.
const (
	FailWindow    = 15 * time.Minute // the same as the lockout window (core.LockWindow)
	FailThreshold = 5                // failed attempts (password or 2FA code) within FailWindow
)

type Finding struct {
	ID, Level, Title, Detail string
	Code                     string
	Args                     map[string]any
}

// LoginInputs: raw data for LoginFindings (read by LoginInputsNow; kept separate so that it can be tested without I/O).
type LoginInputs struct {
	Now   time.Time
	Fails store.LoginFailStats
	New   []store.NewLogin
	Names map[string]string // IP -> name of the tailnet device
}

// LoginInputsNow: an empty user = all accounts.
func LoginInputsNow(a *core.App, user string) LoginInputs {
	in := LoginInputs{Now: a.Now(), Fails: a.Store.LoginFailures(a.Now().Add(-FailWindow).Unix(), user), New: a.Store.NewLogins(a.Now().Add(-store.LoginNewWindow).Unix(), user), Names: map[string]string{}}
	ips := []string{in.Fails.LastIP}
	for _, n := range in.New {
		ips = append(ips, n.IP)
	}
	if in.Fails.Fails+in.Fails.Locked > 0 || len(in.New) > 0 {
		tn := tailnetIfNeeded(a, func(yield func(string)) {
			for _, ip := range ips {
				yield(ip)
			}
		})
		for _, ip := range ips {
			if n := tn.NameOf(ip); n != "" {
				in.Names[ip] = n
			}
		}
	}
	return in
}

// source: "device-name (IP)" when the IP belongs to a known tailnet device, otherwise just the IP.
func source(ip string, names map[string]string) string {
	if n := names[ip]; n != "" {
		return n + " (" + ip + ")"
	}
	if ip == "" {
		return "-"
	}
	return ip
}

// LoginFindings: (1) repeated failed login attempts or a lockout in the last 15 minutes;
// (2) a successful login from a device/IP that the account has never used before (once per device, 24 hours).
func LoginFindings(in LoginInputs) []Finding {
	out := []Finding{}
	f := in.Fails
	src := source(f.LastIP, in.Names)
	total := f.Fails + f.Locked
	switch {
	case f.Locked > 0:
		out = append(out, Finding{store.LoginAlert + "fail", "bad", "Login diblokir karena terlalu banyak percobaan gagal",
			fmt.Sprintf("%d percobaan gagal dan %d login ditolak karena terkunci dalam 15 menit terakhir. Terakhir: akun %q dari %s.", f.Fails, f.Locked, f.LastUser, src),
			"login.locked", map[string]any{"n": f.Fails, "locked": f.Locked, "user": f.LastUser, "src": src}})
	case total >= FailThreshold:
		out = append(out, Finding{store.LoginAlert + "fail", "warn", "Percobaan login gagal berulang",
			fmt.Sprintf("%d percobaan gagal dalam 15 menit terakhir. Terakhir: akun %q dari %s.", f.Fails, f.LastUser, src),
			"login.failures", map[string]any{"n": f.Fails, "user": f.LastUser, "src": src}})
	}
	for _, n := range in.New {
		at := time.Unix(n.At, 0).In(in.Now.Location()).Format("15:04")
		b, o := core.ParseUADetail(n.UA)
		dev := sessionDesc(b, o, source(n.IP, in.Names))
		out = append(out, Finding{store.LoginNewAlert + strconv.FormatInt(n.ID, 10), "warn", "Login dari perangkat baru: " + n.User,
			"Pukul " + at + " dari " + dev + ". Bila bukan Anda, keluarkan sesinya dan ganti kata sandi di halaman Keamanan.",
			"login.new", map[string]any{"user": n.User, "time": at, "browser": b, "os": o, "src": source(n.IP, in.Names)}})
	}
	return out
}
