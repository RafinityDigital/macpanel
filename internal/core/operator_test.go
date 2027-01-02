package core

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/store"
)

// What was chosen for an account stays stored when its role loses a right. These functions are also asked outside the list of routes, so each looks at the right.
func TestWhatWasChosenCountsOnlyWithTheRight(t *testing.T) {
	with := func(role string, rights ...store.Right) *store.Session {
		return &store.Session{User: "budi", Role: role, Rights: rights, Access: store.Access{Sites: []string{"toko", "toko-cabang"}, DBs: []string{"pgsql/toko"}}}
	}
	push := &store.JobRow{User: "webhook", Action: CopyPush + " toko-cabang abc"}
	for _, x := range []struct {
		why                          string
		ss                           *store.Session
		site, db, push, logins, both bool // both: also a site and a database that were not chosen
	}{
		{"view", with(store.RoleOperator, store.RightView), true, false, false, false, false},
		{"view and copies", with(store.RoleOperator, store.RightView, store.RightCopies), true, false, true, false, false},
		{"copies without view", with(store.RoleOperator, store.RightCopies), false, false, false, false, false},
		{"backups", with(store.RoleOperator, store.RightDBBackup), false, true, false, false, false},
		{"database users", with(store.RoleOperator, store.RightDBUsers), false, true, false, false, false},
		{"sign-ins", with(store.RoleOperator, store.RightLogins), false, false, false, true, false},
		{"no rights", with(store.RoleOperator), false, false, false, false, false},
		{"a kind that is not known", with("auditor"), false, false, false, false, false},
		{"admin", with(store.RoleAdmin), true, true, true, true, true},
		{"read-only", with(store.RoleViewer), true, true, true, false, true},
	} {
		if got := SeesSite(x.ss, "toko"); got != x.site {
			t.Errorf("%s: site %v", x.why, got)
		}
		if got := SeesDB(x.ss, "pgsql", "toko"); got != x.db {
			t.Errorf("%s: database %v", x.why, got)
		}
		if got := SeesJob(x.ss, push); got != x.push {
			t.Errorf("%s: what a push did %v", x.why, got)
		}
		if got := SeesAllLogins(x.ss); got != x.logins {
			t.Errorf("%s: sign-ins of others %v", x.why, got)
		}
		if SeesSite(x.ss, "blog") != x.both || SeesDB(x.ss, "pgsql", "blog") != x.both || SeesDB(x.ss, "mysql", "toko") != x.both {
			t.Errorf("%s: what was not chosen", x.why)
		}
		want := "x"
		if x.ss.Limited() {
			want = "x --only-db " + map[bool]string{true: "pgsql/toko"}[x.db]
		}
		if got := strings.Join(OnlyDBs(x.ss, "x"), " "); got != want {
			t.Errorf("%s: lab is told %q, want %q", x.why, got, want)
		}
	}
	for scope, want := range map[string]bool{"read": false, "operate": false, "": false, "full": true} {
		if SeesAllLogins(&store.Session{Role: store.RoleAdmin, Via: "token", Scope: scope}) != want {
			t.Errorf("a token of an admin, %q", scope)
		}
	}
}
