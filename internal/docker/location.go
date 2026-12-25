package docker

import (
	"net/http"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// DockerLocation: GET /api/docker/location. Which disk holds the Docker data, the targets to choose from, and the backup.
func DockerLocation(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	core.LabJSON(a, w, []string{"docker", "location", "status"}, 30e9, "gagal membaca lokasi data Docker")
}

// DockerLocationMove: POST /api/docker/location/move {target}. Job: stop Docker, copy, cmp, switch, start. Only the format of the target is checked here
// ("internal" or /Volumes/<name>); the CLI matches it against the disks that are really mounted, checks APFS, space and any old backup, and undoes the switch
// when Docker fails to start.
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

// DockerLocationForget: POST /api/docker/location/forget-backup {confirm:"hapus"}. Deletes the backup of the last move.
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
