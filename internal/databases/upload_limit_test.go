package databases

import (
	"os"
	"regexp"
	"strconv"
	"testing"
)

// Batas unggah dump di panel tidak berarti apa-apa bila nginx menolaknya lebih dulu (413).
func TestNginxAcceptsTheLargestDumpUpload(t *testing.T) {
	b, err := os.ReadFile("../../nginx/snippets/panel_proxy.conf")
	if err != nil {
		t.Fatal(err)
	}
	m := regexp.MustCompile(`(?m)^client_max_body_size (\d+)m;`).FindSubmatch(b)
	if m == nil {
		t.Fatal("vhost panel memakai batas umum nginx.conf")
	}
	if mb, _ := strconv.Atoi(string(m[1])); mb<<20 <= MaxUpload {
		t.Fatalf("nginx %d MB, panel %d MB", mb, MaxUpload>>20)
	}
}
