package store

import (
	"path/filepath"
	"testing"
	"time"
)

func TestAccountRowsCarryLastLoginAndLiveSessions(t *testing.T) {
	st, err := OpenStore(filepath.Join(t.TempDir(), "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	if err := st.CreateUser("ani", "h", []byte{0}, nil); err != nil {
		t.Fatal(err)
	}
	if err := st.CreateUser("budi", "h", []byte{0}, nil); err != nil {
		t.Fatal(err)
	}
	var ani, budi int64
	_ = st.DB.QueryRow("SELECT id FROM users WHERE name='ani'").Scan(&ani)
	_ = st.DB.QueryRow("SELECT id FROM users WHERE name='budi'").Scan(&budi)
	now := time.Now()

	// ani: dua login berhasil (yang terbaru dipakai), satu gagal yang lebih baru tidak dihitung, login milik budi tidak tercampur.
	st.Audit("ani", "login_ok", "", "1.1.1.1", now.Add(-3*time.Hour))
	st.Audit("ani", "login_trusted", "", "1.1.1.1", now.Add(-2*time.Hour))
	st.Audit("ani", "login_fail", "", "1.1.1.1", now.Add(-1*time.Hour))
	st.Audit("budi", "login_ok", "", "2.2.2.2", now.Add(-30*time.Minute))

	// sesi: satu hidup, satu tahap awal (belum lolos 2FA), satu kedaluwarsa, satu menganggur terlalu lama
	st.NewSession(ani, "full", now)
	st.NewSession(ani, "pwd", now)
	_, exp := st.NewSession(ani, "full", now)
	_, idle := st.NewSession(ani, "full", now)
	if _, err := st.DB.Exec("UPDATE sessions SET expires=? WHERE id=?", now.Add(-time.Minute).Unix(), exp.ID); err != nil {
		t.Fatal(err)
	}
	if _, err := st.DB.Exec("UPDATE sessions SET last_seen=? WHERE id=?", now.Add(-2*DefaultIdle).Unix(), idle.ID); err != nil {
		t.Fatal(err)
	}

	got := map[string]AccountRow{}
	for _, r := range st.AccountRows("ani") {
		got[r.Name] = r
	}
	if want := now.Add(-2 * time.Hour).Unix(); got["ani"].LastLogin != want {
		t.Errorf("login terakhir ani = %d, harus %d (login_trusted terbaru; login_fail tidak dihitung)", got["ani"].LastLogin, want)
	}
	if got["ani"].Sessions != 1 {
		t.Errorf("sesi hidup ani = %d, harus 1 (tahap awal, kedaluwarsa, dan menganggur tidak dihitung)", got["ani"].Sessions)
	}
	if got["budi"].LastLogin != now.Add(-30*time.Minute).Unix() || got["budi"].Sessions != 0 {
		t.Errorf("budi tercampur: %+v", got["budi"])
	}
}

func TestAccountRowsNeverLoggedInIsZero(t *testing.T) {
	st, err := OpenStore(filepath.Join(t.TempDir(), "p.db"))
	if err != nil {
		t.Fatal(err)
	}
	if err := st.CreateUser("baru", "h", []byte{0}, nil); err != nil {
		t.Fatal(err)
	}
	r := st.AccountRows("")
	if len(r) != 1 || r[0].LastLogin != 0 || r[0].Sessions != 0 {
		t.Fatalf("akun baru: %+v", r)
	}
}
