package store

import (
	"path/filepath"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/crypto"
)

func idleStore(t *testing.T) (*Store, int64) {
	t.Helper()
	st, err := OpenStore(filepath.Join(t.TempDir(), "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	if err := st.CreateUser("ani", "h", []byte{0}, nil); err != nil {
		t.Fatal(err)
	}
	var uid int64
	if err := st.DB.QueryRow("SELECT id FROM users WHERE name='ani'").Scan(&uid); err != nil {
		t.Fatal(err)
	}
	return st, uid
}

func TestIdleTTLDefaultsTo30MinutesAndRejectsOtherValues(t *testing.T) {
	st, _ := idleStore(t)
	if st.IdleTTL() != 30*time.Minute {
		t.Fatalf("default %s", st.IdleTTL())
	}
	for _, v := range []string{"0", "-15", "x", "45", "100000", ""} { // a damaged or hand-written row: must never turn into "never sign out"
		st.SetSetting(kIdle, v)
		if st.IdleTTL() != 30*time.Minute {
			t.Errorf("stored value %q is used as %s", v, st.IdleTTL())
		}
	}
	for _, m := range []int{0, 45, -15, 721} {
		if st.SetIdleTTL(m, time.Now()) == nil {
			t.Errorf("%d minutes was accepted", m)
		}
	}
	for _, m := range IdleChoices {
		if err := st.SetIdleTTL(m, time.Now()); err != nil || st.IdleTTL() != time.Duration(m)*time.Minute {
			t.Errorf("%d minutes: %v %s", m, err, st.IdleTTL())
		}
	}
	if last := IdleChoices[len(IdleChoices)-1]; time.Duration(last)*time.Minute != AbsTTL {
		t.Errorf("the longest choice of %d minutes should equal the absolute limit %s", last, AbsTTL)
	}
}

// One value for everything: a session that GetSession rejects must no longer count in the session list or the account list, and the other way around.
func TestEveryIdleRuleFollowsTheSetting(t *testing.T) {
	for _, c := range []struct {
		minutes int
		alive   bool // a session left idle for 20 minutes
	}{{15, false}, {30, true}, {60, true}} {
		st, uid := idleStore(t)
		now := time.Now()
		if err := st.SetIdleTTL(c.minutes, now); err != nil {
			t.Fatal(err)
		}
		tok, quiet := st.NewSession(uid, "full", now)
		_, mine := st.NewSession(uid, "full", now)
		if _, err := st.DB.Exec("UPDATE sessions SET last_seen=? WHERE id=?", now.Add(-20*time.Minute).Unix(), quiet.ID); err != nil {
			t.Fatal(err)
		}
		want := map[bool]int{true: 2, false: 1}[c.alive]
		if n := len(st.LiveSessions(uid, now)); n != want {
			t.Errorf("%d minutes: session list %d, should be %d", c.minutes, n, want)
		}
		if n := st.AccountRows("ani")[0].Sessions; n != want {
			t.Errorf("%d minutes: session count of the account %d, should be %d", c.minutes, n, want)
		}
		if n, err := st.RevokeOtherSessions(uid, mine.ID, now); err != nil || n != want-1 {
			t.Errorf("%d minutes: other sessions signed out %d, should be %d", c.minutes, n, want-1)
		}
		_, _ = st.DB.Exec("INSERT INTO sessions(id,user_id,stage,csrf,created,last_seen,expires) VALUES(?,?,'full','x',?,?,?)",
			quiet.ID, uid, now.Unix(), now.Add(-20*time.Minute).Unix(), now.Add(time.Hour).Unix())
		st.NewSession(uid, "full", now) // a new sign-in prunes abandoned sessions
		var left int
		_ = st.DB.QueryRow("SELECT COUNT(*) FROM sessions WHERE id=?", quiet.ID).Scan(&left)
		if (left == 1) != c.alive {
			t.Errorf("%d minutes: rows left of the idle session=%d", c.minutes, left)
		}
		if ss := st.GetSession(tok, now, 0); (ss != nil) != c.alive {
			t.Errorf("%d minutes: GetSession alive=%v", c.minutes, ss != nil)
		}
	}
}

// A session that has ended keeps its row until its cookie is used again. Raising the limit must not bring it back to life.
func TestRaisingTheLimitDoesNotReviveEndedSessions(t *testing.T) {
	st, uid := idleStore(t)
	now := time.Now()
	tok, _ := st.NewSession(uid, "full", now)
	live, _ := st.NewSession(uid, "full", now.Add(50*time.Minute))
	// The first session was idle for 60 minutes with a limit of 30 minutes: it has ended. Insert its row again, because the second sign-in prunes it.
	_, _ = st.DB.Exec("INSERT OR REPLACE INTO sessions(id,user_id,stage,csrf,created,last_seen,expires) VALUES(?,?,'full','x',?,?,?)",
		crypto.Sha256hex(tok), uid, now.Unix(), now.Unix(), now.Add(AbsTTL).Unix())
	later := now.Add(60 * time.Minute)
	if err := st.SetIdleTTL(240, later); err != nil {
		t.Fatal(err)
	}
	if st.GetSession(tok, later, 0) != nil {
		t.Error("a session that had ended is alive again after the limit was raised")
	}
	if st.GetSession(live, later, 0) == nil {
		t.Error("a session that is still alive was deleted as well")
	}
}
