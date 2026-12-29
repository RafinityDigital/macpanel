package docker

import (
	"net/http"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// DockerPower: POST /api/docker/power {action:start|stop}. Starts/stops the Colima VM as a job in the background: a start can take 1 to 5 minutes (VM boot,
// macOS permission dialogs), so it must not be bound by the usual time limit of a request. It takes the same path as `macpanel service start|stop docker` (autostart
// stays as the user chose it).
func DockerPower(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{ Action string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Action != "start" && in.Action != "stop" {
		core.WriteError(w, 400, "aksi harus start atau stop")
		return
	}
	if in.Action == "stop" && !a.RequireStepUp(w, ss) { // turning it off stops all containers
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "docker_"+in.Action, "", []string{"service", in.Action, "docker"}, ""))
}
