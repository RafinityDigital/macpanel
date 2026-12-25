package core

import (
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

// loopbackPortRE: a port that compose publishes only to loopback ("127.0.0.1:8787:8080"). nginx can target only these ports, so only they link a site to a
// Docker project.
var loopbackPortRE = regexp.MustCompile(`127\.0\.0\.1:(\d{2,5}):\d`)

var composeNames = []string{"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}

const composeMaxBytes = 256 << 10

// ComposeProject: one folder in wwwroot that holds a main compose file, with the loopback ports it publishes.
type ComposeProject struct {
	Name  string   `json:"name"`
	Ports []string `json:"ports"`
}

// ComposeProjects reads the main compose file (not a symlink, at most 256 KB) of each folder in wwwroot. Docker does not have to be running.
func ComposeProjects(wwwroot string) []ComposeProject {
	ents, err := os.ReadDir(wwwroot)
	if err != nil {
		return nil
	}
	var out []ComposeProject
	for _, e := range ents {
		if !e.IsDir() || !SiteRE.MatchString(e.Name()) {
			continue
		}
		dir := filepath.Join(wwwroot, e.Name())
		if fi, err := os.Lstat(dir); err != nil || fi.Mode()&os.ModeSymlink != 0 {
			continue
		}
		for _, n := range composeNames {
			f := filepath.Join(dir, n)
			fi, err := os.Lstat(f)
			if err != nil || !fi.Mode().IsRegular() || fi.Size() > composeMaxBytes {
				continue
			}
			b, err := os.ReadFile(f)
			if err != nil {
				break
			}
			seen := map[string]bool{}
			p := ComposeProject{Name: e.Name(), Ports: []string{}}
			for _, m := range loopbackPortRE.FindAllStringSubmatch(string(b), -1) {
				if !seen[m[1]] {
					seen[m[1]] = true
					p.Ports = append(p.Ports, m[1])
				}
			}
			sort.Strings(p.Ports)
			out = append(out, p)
			break
		}
	}
	return out
}

// ComposePortOwners: loopback port -> name of the compose project that publishes it.
func ComposePortOwners(wwwroot string) map[string]string {
	out := map[string]string{}
	for _, p := range ComposeProjects(wwwroot) {
		for _, port := range p.Ports {
			if _, dup := out[port]; !dup {
				out[port] = p.Name
			}
		}
	}
	return out
}

var proxyPassRE = regexp.MustCompile(`proxy_pass\s+http://127\.0\.0\.1:(\d{2,5})`)

// ProxySiteHosts: loopback port -> host names of the nginx sites (name.<suffix>) that forward to that port. Only *.conf files (paused sites do not count), no
// symlinks, at most 256 KB. It only reads; it exists so that the docker package does not have to import sites.
func ProxySiteHosts(sitesDir, tld string) map[string][]string {
	files, _ := filepath.Glob(filepath.Join(sitesDir, "*.conf"))
	sort.Strings(files)
	out := map[string][]string{}
	for _, f := range files {
		name := strings.TrimSuffix(filepath.Base(f), ".conf")
		fi, err := os.Lstat(f)
		if !SiteRE.MatchString(name) || err != nil || !fi.Mode().IsRegular() || fi.Size() > composeMaxBytes {
			continue
		}
		b, err := os.ReadFile(f)
		if err != nil {
			continue
		}
		seen := map[string]bool{}
		for _, m := range proxyPassRE.FindAllStringSubmatch(string(b), -1) {
			if !seen[m[1]] {
				seen[m[1]] = true
				out[m[1]] = append(out[m[1]], name+"."+tld)
			}
		}
	}
	return out
}
