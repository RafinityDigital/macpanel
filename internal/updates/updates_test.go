package updates

import "testing"

// allow_major may be requested for npm apps and a single formula (a CLI tool or a library that is skipped because of a major version, e.g. fzf 0.75 -> 0.76).
// macpanel update apply refuses a library that is pinned/blocked or not a major skip.
func TestMajorAllowedScope(t *testing.T) {
	for _, tg := range []string{"npm:9router", "ripgrep", "fzf", "openssl@3", "python-cryptography"} {
		if !majorAllowed(tg) {
			t.Errorf("%s should be allowed to request allow_major", tg)
		}
	}
	for _, tg := range []string{"lib:all", "mise:pnpm", "newver:php:8.6", "newver:mise:node@28", "x;id", ""} {
		if majorAllowed(tg) {
			t.Errorf("%s must not be allowed to request allow_major", tg)
		}
	}
}
