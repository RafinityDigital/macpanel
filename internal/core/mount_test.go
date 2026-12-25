package core

import "testing"

func TestValidMount(t *testing.T) {
	ok := []string{"/Volumes/SSD - Ext", "/Volumes/HDD - RA", "/Volumes/Disk_1"}
	bad := []string{"", "/", "/Volumes/", "/Volumes/..", "/Volumes/.", "/Volumes/a/b", "/Volumes/../etc", "/System/Volumes/Data", "/Users/x", "Volumes/a", "/Volumes/-rf", "/Volumes/a\nb", "/Volumes/a\x7f"}
	for _, m := range ok {
		if !ValidMount(m) {
			t.Errorf("should be accepted: %q", m)
		}
	}
	for _, m := range bad {
		if ValidMount(m) {
			t.Errorf("should be rejected: %q", m)
		}
	}
}
