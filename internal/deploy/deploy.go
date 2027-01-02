package deploy

import (
	"net/http"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// deploySteps: all steps that available() in cli/labcli/deploy.py can offer; lab checks again which of them fit the project.
var deploySteps = map[string]bool{"git_pull": true, "composer_install": true, "composer_install_nodev": true, "composer_update": true, "dump_autoload": true,
	"node_install": true, "node_build": true, "artisan_migrate": true, "artisan_storage_link": true, "artisan_optimize_clear": true, "artisan_optimize": true,
	"artisan_queue_restart": true, "fpm_restart": true, "workers_restart": true, "go_build": true, "pip_install": true, "app_migrate": true, "app_restart": true}

// maxSteps is the same as MAX_STEPS in cli/labcli/deploy.py and ui/src/pages/Webhook.tsx. A complete Laravel deploy needs more than 8.
const maxSteps = 12

// stepsOK checks the steps from the client (manual deploy and webhook) and answers 400 when they are rejected.
func stepsOK(w http.ResponseWriter, steps []string) bool {
	if len(steps) < 1 || len(steps) > maxSteps {
		core.WriteError(w, 400, "pilih 1-12 langkah")
		return false
	}
	seen := map[string]bool{}
	for _, s := range steps {
		if !deploySteps[s] {
			core.WriteError(w, 400, "langkah tidak dikenal: "+s)
			return false
		}
		if seen[s] {
			core.WriteError(w, 400, "langkah tidak dikenal atau ganda: "+s)
			return false
		}
		seen[s] = true
	}
	return true
}

type DeployInfo struct {
	Site    string `json:"site"`
	Dir     string `json:"dir"`
	PHP     string `json:"php"`
	Laravel bool   `json:"laravel"`
	Steps   []struct {
		ID    string `json:"id"`
		Label string `json:"label"`
		On    bool   `json:"on"` // ticked to begin with on the Deploy tab
	} `json:"steps"`
	Git *struct {
		Branch    string `json:"branch"`
		Commit    string `json:"commit"`
		Dirty     bool   `json:"dirty"`
		Remote    bool   `json:"remote"`
		Host      string `json:"host"`
		Path      string `json:"path"`
		SSH       bool   `json:"ssh"`
		DeployKey bool   `json:"deploy_key"`
		KeyLost   bool   `json:"key_lost"` // set to use the deploy key, but the key or the accepted fingerprint is not on this Mac (after a reinstall)
	} `json:"git"`
}

func DeployInfoHandler(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name := r.PathValue("name")
	if !core.SiteRE.MatchString(name) || core.ProtectedSites[name] {
		core.WriteError(w, 400, "situs ini dilindungi atau namanya tidak valid")
		return
	}
	res := a.RunLab([]string{"deploy", "info", name}, "")
	var d DeployInfo
	if res.Code != 0 || !core.ParseLabJSON(res.Out, &d) {
		msg, _ := core.CutName(core.Scrub(res.Out))
		if len(msg) > 160 || msg == "" {
			msg = "gagal membaca informasi deploy"
		}
		core.WriteError(w, 502, msg)
		return
	}
	core.WriteJSON(w, 200, d)
}

func DeployRun(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name := r.PathValue("name")
	if !core.SiteRE.MatchString(name) || core.ProtectedSites[name] {
		core.WriteError(w, 400, "situs ini dilindungi atau namanya tidak valid")
		return
	}
	if !a.NotForCopy(w, name) { // `macpanel preview update` runs the same steps closed off
		return
	}
	var in struct{ Steps []string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !stepsOK(w, in.Steps) || !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "deploy", name+" ["+strings.Join(in.Steps, ",")+"]", core.OnlyDBs(ss, "deploy", "run", name, strings.Join(in.Steps, ",")), ""))
}
