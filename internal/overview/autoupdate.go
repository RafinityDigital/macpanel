package overview

import (
	"fmt"
	"strconv"
	"strings"
	"time"

	"github.com/roqianjas/macpanel/internal/core"
	"github.com/roqianjas/macpanel/internal/updates"
)

// Hasil pembaruan otomatis -> audit dan notifikasi. Jalannya sendiri terjadi di LaunchAgent lab di luar panel, jadi panel membaca
// berkas statusnya tiap tick dan menangani setiap jalan tepat satu kali (nomor jalan terakhir disimpan di setelan).

const kAutoSeen = "auto_update_seen"

// autoAlert: peringatan di panel selama pemasangan ditahan setelah kegagalan. Local = tidak dikirim oleh NotifyTick (ringkasan jalan
// itu sudah dikirim sekali oleh AutoUpdateTick, dan pengingat tiap 6 jam untuk hal yang sama hanya mengganggu).
func autoAlert(h *updates.AutoHold) []Alert {
	if h == nil {
		return nil
	}
	detail := "Pemasangan otomatis berhenti sampai Anda memeriksanya di halaman Pembaruan"
	if h.Name != "" {
		detail = h.Name + " gagal diperbarui. " + detail
	}
	code := "autoupdate.failed"
	if h.Name == "" {
		code = "autoupdate.stopped"
	}
	return []Alert{coded(Alert{ID: "autoupdate", Level: "bad", Title: "Pembaruan otomatis gagal", Detail: detail, Link: "#/pembaruan", Local: true}, code, map[string]any{"name": h.Name})}
}

func namesOf(in []updates.AutoItem, max int) string {
	out := []string{}
	for i, x := range in {
		if i == max {
			out = append(out, fmt.Sprintf("+%d lagi", len(in)-max))
			break
		}
		out = append(out, strings.TrimSpace(x.Name+" "+x.To))
	}
	return strings.Join(out, ", ")
}

// AutoSummary: satu pesan untuk satu jalan (judul, isi, tingkat).
func AutoSummary(r *updates.AutoRun) (title, body, level string) {
	parts := []string{}
	if r.Failed != nil {
		parts = append(parts, "Gagal: "+r.Failed.Name+". Sisanya tidak dilanjutkan; periksa di halaman Pembaruan.")
	} else if r.Result == "failed" {
		parts = append(parts, "Terhenti sebelum selesai; periksa di halaman Pembaruan.")
	}
	if len(r.Installed) > 0 {
		parts = append(parts, "Dipasang: "+namesOf(r.Installed, 6)+".")
	}
	if r.Why == "backup" {
		parts = append(parts, "Tidak ada yang dipasang karena belum ada backup baru yang berhasil.")
	}
	if n := len(r.Skipped); n > 0 {
		parts = append(parts, strconv.Itoa(n)+" pembaruan menunggu Anda.")
	}
	switch {
	case r.Result == "failed":
		return "MacPanel: pembaruan otomatis gagal", strings.Join(parts, " "), "bad"
	case len(r.Installed) > 0:
		return fmt.Sprintf("MacPanel: %d alat diperbarui", len(r.Installed)), strings.Join(parts, " "), "ok"
	}
	return "MacPanel: ada pembaruan", strings.Join(parts, " "), "warn"
}

// AutoUpdateTick mencatat jalan baru di audit dan mengirim satu ringkasannya bila layak dan notifikasi ponsel aktif. Batas laju bersama
// tetap berlaku; bila tertahan atau gagal terkirim, dicoba lagi pada tick berikutnya selama jalannya belum berumur sehari.
func AutoUpdateTick(a *core.App, now time.Time) {
	run, _ := updates.ReadAutoState(a.Home)
	if run == nil {
		return
	}
	id := strconv.FormatInt(run.ID, 10) + "@" + strconv.FormatInt(run.At, 10)
	seen := a.Store.Setting(kAutoSeen, "")
	if seen == id {
		return
	}
	if seen != "audit:"+id {
		a.Store.Audit("otomatis", "update_auto_run", run.AuditDetail(), "", now)
		a.Store.SetSetting(kAutoSeen, "audit:"+id)
		updates.ForgetCheck(a)
	}
	if run.Push && now.Unix()-run.Ended < 86400 && !NotifyOnce(a, now, run) {
		return
	}
	a.Store.SetSetting(kAutoSeen, id)
}

// NotifyOnce mengirim ringkasan lewat saluran notifikasi yang sudah diatur. True = selesai (terkirim, atau notifikasi memang mati).
func NotifyOnce(a *core.App, now time.Time, run *updates.AutoRun) bool {
	c := loadConfig(a)
	if !c.Enabled || c.Topic == "" {
		return true
	}
	x := ns(a)
	x.mu.Lock()
	defer x.mu.Unlock()
	if !x.rateOK(now) {
		return false
	}
	title, body, level := AutoSummary(run)
	err := send(x.client, x.allowLocal, c, title, body, level)
	x.record(now, err, c.Topic)
	x.sent = append(x.sent, now)
	return err == nil
}
