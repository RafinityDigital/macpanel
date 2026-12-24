package docker

import (
	"net/http"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// DockerLocation: GET /api/docker/location. Di disk mana data Docker disimpan, tujuan yang bisa dipilih, dan cadangan.
func DockerLocation(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"docker", "location", "status"}, 30e9, "gagal membaca lokasi data Docker")
}

// DockerLocationMove: POST /api/docker/location/move {target}. Job: hentikan Docker, salin, cmp, alihkan, nyalakan.
// Tujuan disaring bentuknya di sini ("internal" atau /Volumes/<nama>); CLI mencocokkannya ke disk yang benar-benar terpasang,
// mengecek APFS, ruang, dan cadangan lama, lalu membatalkan pengalihan bila Docker gagal menyala.
func DockerLocationMove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Target string }
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if in.Target != "internal" && !core.ValidMount(in.Target) {
		core.WriteError(w, 400, "tujuan harus internal atau disk eksternal di /Volumes")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsyncLimit(ss, a.ClientIP(r), "docker_move", in.Target, []string{"docker", "location", "move", in.Target}, "", core.CutoverLimit))
}

// DockerLocationForget: POST /api/docker/location/forget-backup {confirm:"hapus"}. Menghapus cadangan pemindahan terakhir.
func DockerLocationForget(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Confirm string }
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if in.Confirm != "hapus" {
		core.WriteError(w, 400, "ketik hapus untuk menghapus cadangan")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "docker_backup_forget", "", a.Mutate([]string{"docker", "location", "forget-backup"}, ""))
}
