// Package domain: pengaturan akhiran domain lokal global (.lab, .test, ...). Logika ada di `lab domain`; di sini hanya validasi
// masukan, step-up, dan aksi yang butuh password sudo (dnsmasq dan /etc/resolver).
package domain

import (
	"net/http"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Status: akhiran sekarang, situs yang akan ikut berubah, DNS, sertifikat, dan rujukan yang perlu perhatian (hanya membaca).
func Status(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"domain", "status"}, 60*time.Second, "gagal membaca status domain lokal")
}

type tldIn struct {
	TLD        string `json:"tld"`
	Password   string `json:"password"`
	AcceptRisk bool   `json:"accept_risk"`
	Confirm    string `json:"confirm"`
}

func validTLD(w http.ResponseWriter, t string) bool {
	if len(t) > 40 || !core.TLDRe.MatchString(t) {
		core.WriteError(w, 400, "akhiran domain tidak sah (huruf kecil, angka, tanda hubung; maksimal tiga bagian)")
		return false
	}
	return true
}

// Check memeriksa calon akhiran dan menampilkan rencana (nama situs sebelum dan sesudah). Tidak mengubah apa pun.
func Check(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	var in tldIn
	if !core.DecodeJSON(w, r, &in) || !validTLD(w, in.TLD) {
		return
	}
	core.LabJSON(a, w, []string{"domain", "check", in.TLD}, 60*time.Second, "gagal memeriksa akhiran domain")
}

// Set mengganti akhiran. Nama lama tetap dilayani berdampingan sampai Finish. Wajib: step-up, password sudo, dan mengetik ulang akhiran barunya.
func Set(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in tldIn
	if !core.DecodeJSON(w, r, &in) || !validTLD(w, in.TLD) {
		return
	}
	if in.Confirm != in.TLD {
		core.WriteError(w, 400, "konfirmasi harus sama dengan akhiran baru")
		return
	}
	args := []string{"domain", "set", in.TLD, "--password-stdin"}
	if in.AcceptRisk {
		args = append(args, "--accept-risk")
	}
	if !a.LockOr409(w) { // satu aksi mutasi pada satu waktu
		return
	}
	defer a.Mu.Unlock()
	a.RunSudo(w, r, ss, "domain_set", args, in.Password, 300*time.Second)
	in.Password = ""
}

// Finish mematikan nama lama setelah semua perangkat memakai akhiran baru.
func Finish(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	simple(a, w, r, ss, "finish", "domain_finish")
}

// Rollback membatalkan migrasi yang belum diselesaikan dan memulihkan cadangan.
func Rollback(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	simple(a, w, r, ss, "rollback", "domain_rollback")
}

func simple(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session, act, audit string) {
	var in tldIn
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !a.LockOr409(w) {
		return
	}
	defer a.Mu.Unlock()
	a.RunSudo(w, r, ss, audit, []string{"domain", act, "--password-stdin"}, in.Password, 300*time.Second)
	in.Password = ""
}
