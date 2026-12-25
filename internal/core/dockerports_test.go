package core

import (
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func mkproj(t *testing.T, root, name, file, body string) {
	t.Helper()
	d := filepath.Join(root, name)
	if err := os.MkdirAll(d, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(d, file), []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestComposePortOwnersLoopbackOnlyAndDedup(t *testing.T) {
	root := t.TempDir()
	mkproj(t, root, "scopeweaver", "docker-compose.yml", "services:\n  a:\n    ports:\n      - \"127.0.0.1:8787:8080\"\n      - '127.0.0.1:8787:8080'\n      - 127.0.0.1:5433:5432\n")
	mkproj(t, root, "publik", "compose.yaml", "ports:\n  - \"9000:9000\"\n  - \"0.0.0.0:9001:9001\"\n")
	mkproj(t, root, "phpmyadmin", "docker-compose.yaml", "ports: [\"127.0.0.1:8081:80\"]\n")
	got := ComposePortOwners(root)
	want := map[string]string{"8787": "scopeweaver", "5433": "scopeweaver", "8081": "phpmyadmin"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v want %v", got, want)
	}
	ps := ComposeProjects(root)
	for _, p := range ps {
		if p.Name == "scopeweaver" && !reflect.DeepEqual(p.Ports, []string{"5433", "8787"}) {
			t.Fatalf("the ports should be unique and sorted: %v", p.Ports)
		}
		if p.Name == "publik" && len(p.Ports) != 0 {
			t.Fatalf("a port that is not on loopback should not be counted: %v", p.Ports)
		}
	}
}

func TestComposeProjectsIgnoresUnsafeInput(t *testing.T) {
	root := t.TempDir()
	if ComposeProjects(filepath.Join(root, "tidak-ada")) != nil {
		t.Fatal("a missing wwwroot should give nil")
	}
	mkproj(t, root, "Besar", "docker-compose.yml", "127.0.0.1:1111:1\n") // a name with a capital letter does not pass SiteRE
	mkproj(t, root, "gede", "docker-compose.yml", strings.Repeat("x", composeMaxBytes+1)+"\n127.0.0.1:2222:1\n")
	mkproj(t, root, "lain", "docker-compose.bench.yml", "127.0.0.1:3333:1\n")
	outside := t.TempDir()
	if err := os.WriteFile(filepath.Join(outside, "docker-compose.yml"), []byte("127.0.0.1:4444:1\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(outside, filepath.Join(root, "link")); err != nil {
		t.Fatal(err)
	}
	d := filepath.Join(root, "symfile")
	_ = os.MkdirAll(d, 0o755)
	_ = os.Symlink(filepath.Join(outside, "docker-compose.yml"), filepath.Join(d, "docker-compose.yml"))
	got := ComposePortOwners(root)
	if len(got) != 0 {
		t.Fatalf("nothing should be read: %v", got)
	}
}

func TestProxySiteHostsEnabledOnlyAndSafe(t *testing.T) {
	d := t.TempDir()
	w := func(n, body string) {
		if err := os.WriteFile(filepath.Join(d, n), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	w("sw.conf", "server { location / { proxy_pass http://127.0.0.1:8787; }\n location /api { proxy_pass http://127.0.0.1:8787/x; }\n location /w { proxy_pass http://127.0.0.1:9000; } }")
	w("dijeda.conf.disabled", "proxy_pass http://127.0.0.1:8787;")
	w("Besar.conf", "proxy_pass http://127.0.0.1:7777;")
	w("luar.conf", "proxy_pass http://10.0.0.5:6666; proxy_pass http://example.com:5555;")
	w("gede.conf", strings.Repeat("x", composeMaxBytes+1)+"proxy_pass http://127.0.0.1:4444;")
	outside := t.TempDir()
	_ = os.WriteFile(filepath.Join(outside, "o.conf"), []byte("proxy_pass http://127.0.0.1:3333;"), 0o644)
	_ = os.Symlink(filepath.Join(outside, "o.conf"), filepath.Join(d, "sym.conf"))
	got := ProxySiteHosts(d, "test")
	want := map[string][]string{"8787": {"sw.test"}, "9000": {"sw.test"}}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v want %v", got, want)
	}
	if len(ProxySiteHosts(filepath.Join(d, "tidak-ada"), "lab")) != 0 {
		t.Fatal("a missing folder should give an empty result")
	}
}
