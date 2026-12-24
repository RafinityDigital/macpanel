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
		t.Fatalf("bawaan %s", st.IdleTTL())
	}
	for _, v := range []string{"0", "-15", "x", "45", "100000", ""} { // baris rusak atau ditulis tangan: jangan pernah menjadi "tidak pernah keluar"
		st.SetSetting(kIdle, v)
		if st.IdleTTL() != 30*time.Minute {
			t.Errorf("nilai tersimpan %q dipakai sebagai %s", v, st.IdleTTL())
		}
	}
	for _, m := range []int{0, 45, -15, 721} {
		if st.SetIdleTTL(m, time.Now()) == nil {
			t.Errorf("%d menit diterima", m)
		}
	}
	for _, m := range IdleChoices {
		if err := st.SetIdleTTL(m, time.Now()); err != nil || st.IdleTTL() != time.Duration(m)*time.Minute {
			t.Errorf("%d menit: %v %s", m, err, st.IdleTTL())
		}
	}
	if last := IdleChoices[len(IdleChoices)-1]; time.Duration(last)*time.Minute != AbsTTL {
		t.Errorf("pilihan terpanjang %d menit harus sama dengan batas mutlak %s", last, AbsTTL)
	}
}

// Satu nilai untuk semua: sesi yang ditolak GetSession tidak boleh masih dihitung di daftar sesi atau daftar akun, dan sebaliknya.
func TestEveryIdleRuleFollowsTheSetting(t *testing.T) {
	for _, c := range []struct {
		minutes int
		alive   bool // sesi yang didiamkan 20 menit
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
			t.Errorf("%d menit: daftar sesi %d, harus %d", c.minutes, n, want)
		}
		if n := st.AccountRows("ani")[0].Sessions; n != want {
			t.Errorf("%d menit: jumlah sesi akun %d, harus %d", c.minutes, n, want)
		}
		if n, err := st.RevokeOtherSessions(uid, mine.ID, now); err != nil || n != want-1 {
			t.Errorf("%d menit: sesi lain yang dikeluarkan %d, harus %d", c.minutes, n, want-1)
		}
		_, _ = st.DB.Exec("INSERT INTO sessions(id,user_id,stage,csrf,created,last_seen,expires) VALUES(?,?,'full','x',?,?,?)",
			quiet.ID, uid, now.Unix(), now.Add(-20*time.Minute).Unix(), now.Add(time.Hour).Unix())
		st.NewSession(uid, "full", now) // login baru memangkas sesi yang ditinggalkan
		var left int
		_ = st.DB.QueryRow("SELECT COUNT(*) FROM sessions WHERE id=?", quiet.ID).Scan(&left)
		if (left == 1) != c.alive {
			t.Errorf("%d menit: baris sesi yang didiamkan tersisa=%d", c.minutes, left)
		}
		if ss := st.GetSession(tok, now, 0); (ss != nil) != c.alive {
			t.Errorf("%d menit: GetSession hidup=%v", c.minutes, ss != nil)
		}
	}
}

// Sesi yang sudah berakhir masih punya baris sampai cookie-nya dipakai lagi. Menaikkan batas tidak boleh menghidupkannya kembali.
func TestRaisingTheLimitDoesNotReviveEndedSessions(t *testing.T) {
	st, uid := idleStore(t)
	now := time.Now()
	tok, _ := st.NewSession(uid, "full", now)
	live, _ := st.NewSession(uid, "full", now.Add(50*time.Minute))
	// Sesi pertama didiamkan 60 menit dengan batas 30 menit: sudah berakhir. Sisipkan lagi barisnya, karena login kedua memangkasnya.
	_, _ = st.DB.Exec("INSERT OR REPLACE INTO sessions(id,user_id,stage,csrf,created,last_seen,expires) VALUES(?,?,'full','x',?,?,?)",
		crypto.Sha256hex(tok), uid, now.Unix(), now.Unix(), now.Add(AbsTTL).Unix())
	later := now.Add(60 * time.Minute)
	if err := st.SetIdleTTL(240, later); err != nil {
		t.Fatal(err)
	}
	if st.GetSession(tok, later, 0) != nil {
		t.Error("sesi yang sudah berakhir hidup lagi setelah batas dinaikkan")
	}
	if st.GetSession(live, later, 0) == nil {
		t.Error("sesi yang masih hidup ikut terhapus")
	}
}
