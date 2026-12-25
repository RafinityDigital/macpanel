package databases

import (
	"os"
	"regexp"
	"strconv"
	"testing"
)

// The upload limit for dumps in the panel means nothing when nginx rejects the upload first (413).
func TestNginxAcceptsTheLargestDumpUpload(t *testing.T) {
	b, err := os.ReadFile("../../nginx/snippets/panel_proxy.conf")
	if err != nil {
		t.Fatal(err)
	}
	m := regexp.MustCompile(`(?m)^client_max_body_size (\d+)m;`).FindSubmatch(b)
	if m == nil {
		t.Fatal("the panel vhost uses the general limit of nginx.conf")
	}
	if mb, _ := strconv.Atoi(string(m[1])); mb<<20 <= MaxUpload {
		t.Fatalf("nginx %d MB, panel %d MB", mb, MaxUpload>>20)
	}
}
