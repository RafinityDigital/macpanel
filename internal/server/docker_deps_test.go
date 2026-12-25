package server_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

func TestDockerDependentsListsRunningProjectsAndTheirSites(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	proj := filepath.Join(o.App.Wwwroot, "sw")
	if err := os.MkdirAll(proj, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(proj, "docker-compose.yml"), []byte("ports:\n  - \"127.0.0.1:8787:80\"\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(o.App.SitesDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(o.App.SitesDir, "sw.conf"), []byte("server {\n  listen 443 ssl;\n  server_name sw.lab;\n  location / { proxy_pass http://127.0.0.1:8787; }\n}\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	c, b := o.GetJSON("/api/docker/dependents")
	if c != 200 {
		t.Fatalf("%d %s", c, b)
	}
	var d struct {
		Running int `json:"running"`
		Items   []struct {
			Name    string   `json:"name"`
			Kind    string   `json:"kind"`
			Running int      `json:"running"`
			Sites   []string `json:"sites"`
		} `json:"items"`
	}
	if err := json.Unmarshal([]byte(b), &d); err != nil {
		t.Fatal(err)
	}
	if d.Running != 2 || len(d.Items) != 1 || d.Items[0].Name != "sw" || d.Items[0].Kind != "project" || d.Items[0].Running != 2 {
		t.Fatalf("%s", b)
	}
	if len(d.Items[0].Sites) != 1 || !strings.HasPrefix(d.Items[0].Sites[0], "sw.") {
		t.Fatalf("the site should be mapped through the compose port: %s", b)
	}
	if strings.Contains(b, "old") {
		t.Fatalf("a container that has stopped must not be included: %s", b)
	}
}

func TestDockerDependentsNeedsLoginAndFailsClean(t *testing.T) {
	o := testenv.NewWarpEnv(t)
	if c := o.Do("GET", "/api/docker/dependents", "", "", "", nil).Code; c != 401 {
		t.Fatalf("should give 401 without login: %d", c)
	}
}
