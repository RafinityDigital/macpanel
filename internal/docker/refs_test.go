package docker

import (
	"strings"
	"testing"
)

// Tags may contain capital letters. They used to be rejected: images such as minio could not be pulled, and existing ones could not be removed from the panel.
func TestImageRefs(t *testing.T) {
	good := []string{"nginx", "nginx:1.27", "minio/minio:RELEASE.2025-04-22T22-12-26Z", "ghcr.io/o/r:v1.2_A", "localhost:5000/a/b", "nginx@sha256:" + strings.Repeat("a", 64), "a1b2c3d4e5f6"}
	bad := []string{"", "-rf", "--all", "Nginx", "a b", "nginx:1\n", "a;b", "a:" + strings.Repeat("x", 300), "$(x)", ":x", "a:", "a@md5:x"}
	for _, r := range good {
		if !dockerRefRE.MatchString(r) {
			t.Errorf("a valid image was rejected: %q", r)
		}
	}
	for _, r := range bad {
		if dockerRefRE.MatchString(r) {
			t.Errorf("not an image name, but it was accepted: %q", r)
		}
	}
}
