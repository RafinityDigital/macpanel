package core

import (
	"strings"
	"sync"
	"time"
)

// PassLimiter membatasi percobaan password sudo yang salah per pengguna, supaya panel tidak bisa dipakai menebak password login Mac.
// Satu pembatas dipakai bersama oleh semua fitur yang meneruskan password ke sudo (pasang helper firewall, pasang/hapus WARP):
// menebak lewat fitur yang berbeda tidak menambah jatah.
type PassLimiter struct {
	mu  sync.Mutex
	bad map[string][]time.Time
	run map[string]int // sedang diuji sudo, hasilnya belum diketahui
	Max int
	Win time.Duration
}

// SudoPass: pembatas bersama untuk semua endpoint yang menerima password sudo.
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

// Begin mengambil satu jatah SEBELUM password diteruskan ke sudo; percobaan yang masih berjalan ikut dihitung. Dengan Locked lalu Fail,
// permintaan serentak sama-sama lolos pemeriksaan sebelum kegagalan pertama tercatat. false = terkunci; bila true, akhiri dengan End.
func (l *PassLimiter) Begin(user string, now time.Time) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	if len(l.recent(user, now))+l.run[user] >= l.Max {
		return false
	}
	l.run[user]++
	return true
}

// End mengembalikan jatah dari Begin. bad = sudo menolak password itu.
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

// Locked: true bila pengguna sudah mencapai batas dalam jendela waktu.
func (l *PassLimiter) Locked(user string, now time.Time) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	return len(l.recent(user, now))+l.run[user] >= l.Max
}

// Fail mencatat satu percobaan salah.
func (l *PassLimiter) Fail(user string, now time.Time) {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.bad[user] = append(l.recent(user, now), now)
}

// Reset menghapus hitungan satu pengguna (setelah berhasil).
func (l *PassLimiter) Reset(user string) {
	l.mu.Lock()
	defer l.mu.Unlock()
	delete(l.bad, user)
}

// ResetAll mengosongkan semua hitungan (dipakai tes; keadaannya global per proses).
func (l *PassLimiter) ResetAll() {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.bad, l.run = map[string][]time.Time{}, map[string]int{}
}

// ValidPassword: bukan validasi isi password, hanya batas aman sebelum dikirim ke sudo (satu baris, tanpa NUL, tidak kosong, maks 256).
func ValidPassword(p string) bool {
	return p != "" && len(p) <= 256 && !strings.ContainsAny(p, "\n\r\x00")
}

// ExitBadPassword: kode keluar `lab ... --password-stdin` bila password sudo salah.
const ExitBadPassword = 3
