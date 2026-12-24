package docker

import (
	"strings"
	"testing"
)

// Tag boleh berhuruf besar. Dulu ditolak: image seperti minio tidak bisa ditarik, dan yang sudah ada tidak bisa dihapus dari panel.
func TestImageRefs(t *testing.T) {
	good := []string{"nginx", "nginx:1.27", "minio/minio:RELEASE.2025-04-22T22-12-26Z", "ghcr.io/o/r:v1.2_A", "localhost:5000/a/b", "nginx@sha256:" + strings.Repeat("a", 64), "a1b2c3d4e5f6"}
	bad := []string{"", "-rf", "--all", "Nginx", "a b", "nginx:1\n", "a;b", "a:" + strings.Repeat("x", 300), "$(x)", ":x", "a:", "a@md5:x"}
	for _, r := range good {
		if !dockerRefRE.MatchString(r) {
			t.Errorf("image sah ditolak: %q", r)
		}
	}
	for _, r := range bad {
		if dockerRefRE.MatchString(r) {
			t.Errorf("bukan nama image, tetapi diterima: %q", r)
		}
	}
}
