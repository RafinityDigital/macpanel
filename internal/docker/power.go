package docker

import (
	"net/http"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// DockerPower: POST /api/docker/power {action:start|stop}. Menyalakan/mematikan VM Colima sebagai job di latar:
// start bisa 1 sampai 5 menit (boot VM, dialog izin macOS), jadi tidak boleh terikat batas request biasa.
// Jalurnya sama dengan `lab service start|stop docker` (autostart tetap seperti pilihan pengguna).
func DockerPower(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Action string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Action != "start" && in.Action != "stop" {
		core.WriteError(w, 400, "aksi harus start atau stop")
		return
	}
	if in.Action == "stop" && !a.RequireStepUp(w, ss) { // mematikan menghentikan semua container
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "docker_"+in.Action, "", []string{"service", in.Action, "docker"}, ""))
}
