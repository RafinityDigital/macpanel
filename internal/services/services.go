package services

import (
	"encoding/json"
	"errors"
	"net/http"
	"regexp"
	"strconv"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

type ServiceInfo struct {
	ID        string `json:"id"`
	Label     string `json:"label"`
	Group     string `json:"group"`
	Kind      string `json:"kind"`
	Version   string `json:"version"`
	State     string `json:"state"`
	Port      int    `json:"port,omitempty"`
	Installed bool   `json:"installed"`
	Ctl       bool   `json:"ctl"`
	Optional  bool   `json:"optional"`
	Desc      string `json:"desc"`
	HasLog    bool   `json:"has_log"`
	// Autostart is only set for Docker (Colima); it is null for other services.
	Autostart *bool `json:"autostart"`
	// Off: Stop turned it off, so it is not running on purpose.
	Off bool `json:"off"`
}

var svcIDRE = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]{0,18}[a-z0-9])?(\.[0-9]{1,2})?$`)

var svcActions = map[string]bool{"start": true, "stop": true, "restart": true}

var optionalApp = map[string]bool{"memcached": true, "mailpit": true, "9router": true, "docker": true, "httpd": true, "cloudflared": true, "menubar": true}

var SvcStates = map[string]bool{"running": true, "stopped": true, "not_installed": true, "error": true}

// svcCache: one read of `macpanel service list` is shared by /api/services and /api/alerts. Without it every page starts two lab processes (about 1 s each). One
// guard for all callers (single-flight); stale after svcTTL or as soon as a mutating action finishes (MutGen changes).
type svcCache struct {
	mu   sync.Mutex
	rows []ServiceInfo
	at   time.Time
	gen  uint64
	ok   bool
}

const svcTTL = 5 * time.Second

var errSvcList = errors.New("gagal membaca daftar layanan")
var errSvcParse = errors.New("keluaran layanan tidak terbaca")

// CachedList returns a copy of the service list; an error is not cached.
func CachedList(a *core.App) ([]ServiceInfo, error) {
	c := core.Local[svcCache](a, "svc-list")
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.ok && c.gen == a.MutGen.Load() && a.Now().Sub(c.at) < svcTTL {
		return append([]ServiceInfo{}, c.rows...), nil
	}
	gen := a.MutGen.Load()
	res := a.RunLabTimeout([]string{"service", "list", "--json"}, "", 40*time.Second)
	if res.Code != 0 {
		c.ok = false
		return nil, errSvcList
	}
	rows := []ServiceInfo{}
	if err := json.Unmarshal([]byte(res.Out), &rows); err != nil {
		c.ok = false
		return nil, errSvcParse
	}
	for i := range rows { // values from lab are limited once more on the panel side
		if !SvcStates[rows[i].State] {
			rows[i].State = "error"
		}
	}
	c.rows, c.at, c.gen, c.ok = rows, a.Now(), gen, true
	return append([]ServiceInfo{}, rows...), nil
}

func ServicesList(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	rows, err := CachedList(a)
	if err != nil {
		core.WriteError(w, 502, err.Error())
		return
	}
	core.WriteJSON(w, 200, map[string]any{"services": rows})
}

func svcParams(w http.ResponseWriter, r *http.Request) (string, bool) {
	id := r.PathValue("id")
	if !svcIDRE.MatchString(id) {
		core.WriteError(w, 400, "id layanan tidak valid")
		return "", false
	}
	return id, true
}

func ServiceAction(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	id, ok := svcParams(w, r)
	if !ok {
		return
	}
	act := r.PathValue("action")
	if !svcActions[act] {
		core.WriteError(w, 400, "aksi harus start, stop, atau restart")
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if id == "panel" || id == "dnsmasq" {
		core.WriteError(w, 400, "layanan ini tidak dikendalikan dari panel")
		return
	}
	if act != "start" && !a.RequireStepUp(w, ss) { // stopping/restarting can cut off sites and databases
		return
	}
	args := []string{"service", act, id}
	if id != "docker" {
		a.Record(w, ss, a.ClientIP(r), "service_"+act, id, a.Mutate(args, ""))
		return
	}
	// The Docker VM needs up to 5 minutes to start, and up to 150 seconds to stop; the normal limit (120 seconds) cuts it off halfway.
	a.Mu.Lock()
	res := a.RunLabTimeout(args, "", a.LongTimeout)
	a.MutGen.Add(1)
	a.Mu.Unlock()
	a.Record(w, ss, a.ClientIP(r), "service_"+act, id, res)
}

// autostartIDs: services that have a switch for automatic start. A closed list, not free input.
var autostartIDs = map[string]bool{"docker": true}

func ServiceAutostart(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	id, ok := svcParams(w, r)
	if !ok {
		return
	}
	if !autostartIDs[id] {
		core.WriteError(w, 400, "layanan ini tidak punya pengaturan nyala otomatis")
		return
	}
	var in struct {
		Enabled *bool `json:"enabled"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Enabled == nil {
		core.WriteError(w, 400, "enabled wajib diisi (true atau false)")
		return
	}
	if !a.RequireStepUp(w, ss) { // changes what happens when the Mac starts
		return
	}
	v := "off"
	if *in.Enabled {
		v = "on"
	}
	a.Record(w, ss, a.ClientIP(r), "service_autostart_"+v, id, a.Mutate([]string{"service", "autostart", id, v}, ""))
}

func ServiceLogs(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	id, ok := svcParams(w, r)
	if !ok {
		return
	}
	n := 60
	if q := r.URL.Query().Get("n"); q != "" {
		v, err := strconv.Atoi(q)
		if err != nil || !core.LogN.MatchString(q) || v < 1 || v > 500 {
			core.WriteError(w, 400, "n 1-500")
			return
		}
		n = v
	}
	res := a.RunLab([]string{"service", "logs", id, "-n", strconv.Itoa(n)}, "")
	if res.Code != 0 {
		core.WriteError(w, 404, "log tidak tersedia untuk layanan ini")
		return
	}
	core.WriteJSON(w, 200, map[string]any{"id": id, "log": core.CleanLog(res.Out)})
}

func AppInstall(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	id := r.PathValue("id")
	if !optionalApp[id] {
		core.WriteError(w, 400, "aplikasi tidak ada di katalog")
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "app_install", id, []string{"app", "install", id}, ""))
}

func AppRemove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	id := r.PathValue("id")
	if !optionalApp[id] {
		core.WriteError(w, 400, "aplikasi tidak ada di katalog")
		return
	}
	var in struct{ Confirm string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Confirm != id {
		core.WriteError(w, 400, "ketik ulang nama aplikasi untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "app_remove", id, []string{"app", "remove", id}, ""))
}
