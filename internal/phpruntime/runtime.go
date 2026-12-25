package phpruntime

import (
	"net/http"
	"regexp"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

type RuntimeInfo struct {
	Tool    string `json:"tool"`
	Version string `json:"version"`
	Default bool   `json:"default"`
	Pruned  bool   `json:"pruned"`
}

var runtimeLineRE = regexp.MustCompile(`^(node|go|python|pnpm)\s+(\S+)(.*)$`)

func ParseRuntime(out string) []RuntimeInfo {
	res := []RuntimeInfo{}
	for _, l := range strings.Split(out, "\n") {
		if m := runtimeLineRE.FindStringSubmatch(strings.TrimSpace(l)); m != nil {
			res = append(res, RuntimeInfo{Tool: m[1], Version: m[2], Default: strings.Contains(m[3], "config.toml"), Pruned: strings.Contains(m[3], "pruned")})
		}
	}
	return res
}

var versionRE = regexp.MustCompile(`^(latest|lts|[0-9]+(\.[0-9]+){0,2})$`)

// noMise is the exit code of `lab runtime` when mise is not installed (NO_MISE in cli/labcli/runtime.py).
const noMise = 4

// labError passes on a one-line reason from `lab`; any other output (a traceback, for example) becomes the general message.
func labError(res core.Result, fallback string) string {
	why, ok := strings.CutPrefix(strings.TrimSpace(res.Out), "lab: ")
	if !ok || strings.Contains(why, "\n") || len(why) > 400 {
		return fallback
	}
	return why
}

// RuntimeList: without mise the list is empty with missing=true, so the page offers an install button instead of an error that no retry can fix.
func RuntimeList(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	res := a.RunLab([]string{"runtime", "list"}, "")
	missing := res.Code == noMise
	if res.Code != 0 && !missing {
		core.WriteError(w, 502, labError(res, "gagal membaca daftar runtime"))
		return
	}
	list := []RuntimeInfo{}
	if !missing {
		list = ParseRuntime(res.Out)
	}
	core.WriteJSON(w, 200, map[string]any{"runtimes": list, "tools": []string{"node", "go", "python", "pnpm"}, "missing": missing})
}

func rtParams(w http.ResponseWriter, r *http.Request) (string, string, bool) {
	t, v := r.PathValue("tool"), r.PathValue("version")
	if !core.RuntimeTools[t] || !versionRE.MatchString(v) {
		core.WriteError(w, 400, "tool atau versi tidak valid")
		return "", "", false
	}
	return t, v, true
}

func RuntimeInstall(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	t, v, ok := rtParams(w, r)
	if !ok {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "runtime_install", t+"@"+v, []string{"runtime", "install", t, v}, ""))
}

func RuntimeUse(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	t, v, ok := rtParams(w, r)
	if !ok {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "runtime_use", t+"@"+v, a.Mutate([]string{"runtime", "use", t, v}, ""))
}

func RuntimeRemove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	t, v, ok := rtParams(w, r)
	if !ok {
		return
	}
	var in struct{ Confirm string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Confirm != t+"@"+v {
		core.WriteError(w, 400, "ketik ulang "+t+"@"+v+" untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "runtime_remove", t+"@"+v, a.Mutate([]string{"runtime", "remove", t, v}, ""))
}
