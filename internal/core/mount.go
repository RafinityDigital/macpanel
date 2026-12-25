package core

import "strings"

// ValidMount: /Volumes/<one name>, without another separator, "..", control characters, or a leading "-" (not a CLI option). Only the form is filtered here;
// the CLI still matches the path against the disks that are really mounted.
func ValidMount(m string) bool {
	name, ok := strings.CutPrefix(m, "/Volumes/")
	if !ok || name == "" || len(m) > 255 || strings.Contains(name, "/") || name == "." || name == ".." || strings.HasPrefix(name, "-") {
		return false
	}
	for _, c := range name {
		if c < 0x20 || c == 0x7f {
			return false
		}
	}
	return true
}
