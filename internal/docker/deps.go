package docker

import (
	"encoding/json"
	"net/http"
	"regexp"
	"sort"
	"strconv"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Dependent: something that stops along with Docker. Sites holds the nginx sites that forward to the ports of that project.
type Dependent struct {
	Name    string   `json:"name"`
	Kind    string   `json:"kind"` // project | container
	Running int      `json:"running"`
	Sites   []string `json:"sites"`
}

type dependents struct {
	Running int         `json:"running"`
	Items   []Dependent `json:"items"`
}

const maxDependents = 200

// buildDependents combines the running containers (grouped by compose project) with the sites that depend on them through a loopback port. Pure (no I/O) so
// that it is easy to test.
func buildDependents(cs []overviewContainer, owners map[string]string, hostsByPort map[string][]string) dependents {
	by := map[string]*Dependent{}
	order := []string{}
	get := func(kind, name string) *Dependent {
		k := kind + "|" + name
		if d, ok := by[k]; ok {
			return d
		}
		d := &Dependent{Name: name, Kind: kind, Sites: []string{}}
		by[k] = d
		order = append(order, k)
		return d
	}
	out := dependents{Items: []Dependent{}}
	byPort := map[string]*Dependent{}
	for _, c := range cs {
		if c.State != "running" {
			continue
		}
		out.Running++
		kind, name := "project", c.Project
		if name == "" {
			kind, name = "container", c.Name
		}
		if name == "" {
			continue
		}
		d := get(kind, name)
		d.Running++
		for _, p := range hostPorts(c.Ports) {
			byPort[p] = d
		}
	}
	for port, hosts := range hostsByPort {
		dep := byPort[port] // container ports that are really open: also from `docker run` and from projects outside wwwroot
		if dep == nil {
			dep = by["project|"+owners[port]]
		}
		if dep != nil {
			dep.Sites = append(dep.Sites, hosts...)
		}
	}
	sort.Strings(order)
	for _, k := range order {
		if len(out.Items) >= maxDependents {
			break
		}
		d := by[k]
		sort.Strings(d.Sites)
		d.Sites = dedupe(d.Sites)
		out.Items = append(out.Items, *d)
	}
	return out
}

type overviewContainer struct {
	Name    string `json:"name"`
	State   string `json:"state"`
	Project string `json:"project"`
	Ports   string `json:"ports"` // `docker ps` format: "127.0.0.1:8000-8002->80-82/tcp, 9000/tcp"
}

var hostPortRE = regexp.MustCompile(`:(\d{1,5})(?:-(\d{1,5}))?->`)

// hostPorts: the ports on the Mac that this container opens.
func hostPorts(s string) []string {
	out := []string{}
	for _, m := range hostPortRE.FindAllStringSubmatch(s, -1) {
		from, _ := strconv.Atoi(m[1])
		to, _ := strconv.Atoi(m[2])
		for p := from; p <= max(from, min(to, from+999)); p++ {
			out = append(out, strconv.Itoa(p))
		}
	}
	return out
}

// DockerDependents: what would stop as well if Docker were turned off now (read-only).
func DockerDependents(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	res := a.RunLabTimeout([]string{"docker", "overview"}, "", 40*time.Second)
	var ov struct {
		Containers []overviewContainer `json:"containers"`
	}
	if res.Code != 0 || json.Unmarshal([]byte(res.Out), &ov) != nil {
		core.WriteError(w, 502, "gagal membaca Docker")
		return
	}
	core.WriteJSON(w, 200, buildDependents(ov.Containers, core.ComposePortOwners(a.Wwwroot), core.ProxySiteHosts(a.SitesDir, a.TLD)))
}

func dedupe(s []string) []string {
	out := make([]string, 0, len(s))
	for i, v := range s {
		if i == 0 || v != s[i-1] {
			out = append(out, v)
		}
	}
	return out
}
