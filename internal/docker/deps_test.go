package docker

import (
	"reflect"
	"testing"
)

func TestBuildDependentsGroupsRunningAndMapsSites(t *testing.T) {
	cs := []overviewContainer{
		{Name: "scopeweaver-app-1", State: "running", Project: "scopeweaver"},
		{Name: "scopeweaver-postgres-1", State: "running", Project: "scopeweaver"},
		{Name: "phpmyadmin-app-1", State: "exited", Project: "phpmyadmin"},
		{Name: "lepas", State: "running"},
		{Name: "", State: "running"},
	}
	owners := map[string]string{"8787": "scopeweaver", "8081": "phpmyadmin"}
	rows := map[string][]string{
		"8787": {"scopeweaver.lab", "alias.lab", "scopeweaver.lab"},
		"8081": {"pma.lab"},
		"9999": {"lain.lab"},
	}
	d := buildDependents(cs, owners, rows)
	if d.Running != 4 {
		t.Fatalf("running=%d", d.Running)
	}
	want := []Dependent{
		{Name: "lepas", Kind: "container", Running: 1, Sites: []string{}},
		{Name: "scopeweaver", Kind: "project", Running: 2, Sites: []string{"alias.lab", "scopeweaver.lab"}},
	}
	if !reflect.DeepEqual(d.Items, want) {
		t.Fatalf("got %+v", d.Items)
	}
}

func TestBuildDependentsEmptyAndCapped(t *testing.T) {
	d := buildDependents(nil, nil, nil)
	if d.Running != 0 || d.Items == nil || len(d.Items) != 0 {
		t.Fatalf("empty should be [], not null: %+v", d)
	}
	var cs []overviewContainer
	for i := 0; i < maxDependents+50; i++ {
		cs = append(cs, overviewContainer{Name: "c" + string(rune('a'+i%26)) + string(rune('a'+i/26%26)) + string(rune('a'+i/676)), State: "running"})
	}
	d = buildDependents(cs, nil, nil)
	if len(d.Items) != maxDependents || d.Running != maxDependents+50 {
		t.Fatalf("the list should be limited to %d while the running count stays correct: items=%d running=%d", maxDependents, len(d.Items), d.Running)
	}
}

// Sites that depend on `docker run` or on a project outside wwwroot go down too; these used to be missing, because only compose files in wwwroot were checked.
func TestBuildDependentsFindsSitesFromOpenPorts(t *testing.T) {
	cs := []overviewContainer{
		{Name: "lepas", State: "running", Ports: "127.0.0.1:9000->80/tcp, 443/tcp"},
		{Name: "luar-web-1", State: "running", Project: "luar", Ports: "127.0.0.1:8000-8002->80-82/tcp"},
		{Name: "mati", State: "exited", Ports: "127.0.0.1:9100->80/tcp"},
	}
	d := buildDependents(cs, map[string]string{"9100": "mati"}, map[string][]string{"9000": {"a.lab"}, "8002": {"b.lab"}, "9100": {"c.lab"}, "443": {"d.lab"}, "7000": {"e.lab"}})
	want := []Dependent{{Name: "lepas", Kind: "container", Running: 1, Sites: []string{"a.lab"}}, {Name: "luar", Kind: "project", Running: 1, Sites: []string{"b.lab"}}}
	if !reflect.DeepEqual(d.Items, want) {
		t.Fatalf("got %+v", d.Items)
	}
}
