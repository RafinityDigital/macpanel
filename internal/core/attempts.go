package core

import (
	"strconv"

	"github.com/roqianjas/macpanel/internal/store"
)

// Penghitung percobaan dipisah menurut siapa yang menebak, supaya penguncian tidak menjadi alat untuk mengunci pemiliknya:
//   - login dari perangkat yang belum dikenal: per pasangan akun+IP, per akun (semua IP, lebih longgar), dan per IP;
//   - login dari perangkat tepercaya: per perangkat, jadi tebakan orang lain tidak menghalanginya;
//   - kode 2FA: per akun dari semua IP. Penebaknya sudah memegang kata sandi dan kodenya hanya 6 digit, jadi batasnya tetap ketat;
//   - pemegang sesi (step-up, ganti kata sandi, 2FA): per akun, terpisah dari login.

// LoginLimits: nama di sini isian bebas dari klien, jadi tiap jenis kunci punya awalan sendiri. Dengan awalan yang sama, nama "admin|<IP pemilik>" menghasilkan
// kunci milik pemiliknya dan 5 tebakan menguncinya.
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

// Attempt: jatah satu percobaan menebak rahasia (kata sandi, kode 2FA).
type Attempt struct {
	a      *App
	ids    []int64
	failed bool
}

// BeginAttempt mengambil jatah SEBELUM rahasia diperiksa; percobaan yang sedang berjalan ikut dihitung. Memeriksa kunci lalu mencatat
// kegagalan sesudahnya adalah dua langkah: permintaan serentak sama-sama lolos sebelum ada kegagalan yang tercatat, jadi batasnya tidak
// berlaku untuk tebakan yang dikirim bersamaan. ok=false berarti terkunci.
//
// Pemakaian: `at, ok := a.BeginAttempt(...)`, `defer at.Done()`, lalu `at.Fail()` tepat di tempat tebakan terbukti salah.
func (a *App) BeginAttempt(limits []store.Limit) (*Attempt, bool) {
	now := a.Now()
	ids, ok := a.Store.TakeAttempts(limits, now.Add(-LockWindow), now)
	if !ok {
		return nil, false
	}
	return &Attempt{a: a, ids: ids}, true
}

// Fail: tebakan salah, jatahnya tetap terpakai sampai jendela penguncian lewat.
func (t *Attempt) Fail() { t.failed = true }

// Done mengembalikan jatah percobaan yang tidak gagal (rahasia benar, atau permintaan ditolak sebelum rahasia diperiksa).
func (t *Attempt) Done() {
	if !t.failed {
		t.a.Store.ReturnAttempts(t.ids)
		t.ids = nil // boleh dipanggil dua kali; id baris yang sudah dihapus bisa dipakai lagi oleh percobaan lain
	}
}

// ClearLogin menghapus hitungan salah milik pemilik akun setelah ia masuk. Hitungan per akun (semua IP) dan per IP dibiarkan:
// keduanya juga membatasi orang lain yang sedang menebak akun yang sama.
func (t *Attempt) ClearLogin(name, ip string) {
	t.Done()
	t.a.Store.ClearAttempts("u:" + name + "|" + ip)
	t.a.Store.ClearAttempts("t:" + name)
}

// AuditLocked mencatat penolakan karena terkunci, paling banyak MaxPerUser baris per IP per jendela. Penolakan tidak memakan jatah apa
// pun, jadi tanpa batas ini klien tanpa akun bisa menulis baris audit sebanyak permintaan yang ia kirim.
func (a *App) AuditLocked(name, action, detail, ip string) {
	now := a.Now()
	if _, ok := a.Store.TakeAttempts([]store.Limit{{Key: "log:" + ip, Max: MaxPerUser}}, now.Add(-LockWindow), now); ok {
		a.Store.Audit(name, action, detail, ip, now)
	}
}

// Locked dan Fail: penghitung penerima webhook, per IP pengirim. Terpisah dari hitungan login: pengirimnya datang dari internet, dan lewat tunnel yang tidak
// menyebut alamat asli semuanya tampak dari 127.0.0.1, sehingga webhook palsu akan mengunci form masuk di Mac ini.
func (a *App) Locked(name, _ string) bool {
	return a.Store.CountAttempts("w:"+name, a.Now().Add(-LockWindow)) >= MaxPerUser
}

func (a *App) Fail(name, _ string) { a.Store.AddAttempt("w:"+name, a.Now()) }
