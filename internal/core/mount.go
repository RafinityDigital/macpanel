package core

import "strings"

// ValidMount: /Volumes/<satu nama>, tanpa pemisah lain, "..", karakter kendali, atau awalan "-" (bukan opsi CLI).
// Hanya bentuk yang disaring di sini; CLI tetap mencocokkan jalur ke disk yang benar-benar terpasang.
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
