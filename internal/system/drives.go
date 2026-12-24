package system

import (
	"encoding/json"
	"net/http"
	"regexp"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// driveIDRE: hanya pengenal diskutil (disk5, disk5s1). Kepemilikan (harus volume disk eksternal fisik, bukan disk internal)
// diperiksa CLI terhadap `diskutil list external physical` yang dibaca saat itu juga.
var driveIDRE = regexp.MustCompile(`^disk[0-9]{1,4}(s[0-9]{1,4})?$`)

// ValidDriveID dipakai juga oleh tes.
func ValidDriveID(id string) bool { return driveIDRE.MatchString(id) }

// SysDrives: GET /api/sys/drives. Disk eksternal fisik yang tercolok beserta volumenya, terpasang atau belum. Hanya baca.
func SysDrives(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"sys", "drive", "list"}, 60*time.Second, "gagal membaca disk eksternal")
}

// SysDriveCheck: GET /api/sys/drive/check?id=disk5s1[&eject=1]. Apakah volume (atau seluruh disk fisiknya) aman dilepas:
// Docker, backup yang berjalan, file terbuka. Hanya baca; dialog Lepas menampilkannya sebelum pengguna menekan tombol.
func SysDriveCheck(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	id := r.URL.Query().Get("id")
	if !ValidDriveID(id) {
		core.WriteError(w, 400, "pengenal disk tidak valid")
		return
	}
	args := []string{"sys", "drive", "check", id}
	if r.URL.Query().Get("eject") == "1" {
		args = append(args, "--eject")
	}
	res := a.RunLabTimeout(args, "", 45*time.Second)
	var raw map[string]any
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &raw) {
		core.WriteError(w, 400, labMessage(res.Out, "gagal memeriksa pemakaian disk"))
		return
	}
	core.WriteJSON(w, 200, raw)
}

// labMessage: baris galat terakhir dari lab (tanpa awalan "lab: "), disamarkan dan dibatasi panjangnya.
func labMessage(out, fallback string) string {
	lines := strings.Split(strings.TrimSpace(core.Scrub(out)), "\n")
	msg := strings.TrimPrefix(strings.TrimSpace(lines[len(lines)-1]), "lab: ")
	if msg == "" {
		return fallback
	}
	if len(msg) > 400 {
		msg = msg[:400]
	}
	return msg
}

// SysDriveAct: POST /api/sys/drive {action: mount|unmount|eject, id, force, confirm}. Dijalankan sebagai job (diskutil bisa
// menunggu belasan detik) dan diaudit. Melepas/mengeluarkan butuh konfirmasi kata sandi ulang; paksa juga butuh confirm "paksa".
// CLI mengulang cek keamanan (Docker, backup, file terbuka) tepat sebelum diskutil, jadi cek di dialog bukan satu-satunya pagar.
func SysDriveAct(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Action  string
		ID      string
		Force   bool
		Confirm string
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	switch in.Action {
	case "mount", "unmount", "eject":
	default:
		core.WriteError(w, 400, "aksi harus mount, unmount, atau eject")
		return
	}
	if !ValidDriveID(in.ID) {
		core.WriteError(w, 400, "pengenal disk tidak valid")
		return
	}
	args := []string{"sys", "drive", in.Action, in.ID}
	if in.Action != "mount" {
		if in.Force {
			if in.Confirm != "paksa" {
				core.WriteError(w, 400, "ketik paksa untuk melepas disk yang masih dipakai")
				return
			}
			args = append(args, "--force")
		}
		if !a.RequireStepUp(w, ss) {
			return
		}
	} else if in.Force {
		core.WriteError(w, 400, "paksa hanya untuk melepas")
		return
	}
	detail := in.ID
	if in.Force {
		detail += " (paksa)"
	}
	before := mountedNow(a)
	// Setelah selesai, buang cache daftar disk supaya kartu, Ringkasan, dan Pantau langsung melihat perubahan.
	core.RespondAsync(w, a.StartAsyncThen(ss, a.ClientIP(r), "drive_"+in.Action, detail, args, "", func() {
		forgetVolumes(a)
		if in.Action != "mount" {
			markReleased(a, before)
		}
	}))
}

const kReleased = "vol_released"

// ReleasedVolumes: titik pasang yang dilepas atau dikeluarkan dari panel dan kapan, supaya tidak dikira disk yang putus sendiri.
func ReleasedVolumes(a *core.App) map[string]int64 {
	m := map[string]int64{}
	_ = json.Unmarshal([]byte(a.Store.Setting(kReleased, "")), &m)
	return m
}

func mountedNow(a *core.App) []string {
	vols := core.Local[volHolder](a, "volumes").c.peek()
	if vols == nil { // belum pernah dibaca sejak panel dimulai
		vols = volumesInfo(a)
	}
	out := []string{}
	for _, v := range vols {
		out = append(out, v.Mount)
	}
	return out
}

// markReleased mencatat volume yang benar-benar hilang sesudah aksi; aksi yang gagal tidak mencatat apa pun.
func markReleased(a *core.App, before []string) {
	still := map[string]bool{}
	for _, v := range volumesInfo(a) {
		still[v.Mount] = true
	}
	now, m := a.Now().Unix(), ReleasedVolumes(a)
	for k, t := range m {
		if now-t > 86400 {
			delete(m, k)
		}
	}
	for _, mount := range before {
		if !still[mount] {
			m[mount] = now
		}
	}
	if b, err := json.Marshal(m); err == nil {
		_ = a.Store.SetSetting(kReleased, string(b))
	}
}
