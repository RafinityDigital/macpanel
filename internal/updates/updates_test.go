package updates

import "testing"

// allow_major boleh diminta untuk aplikasi npm dan formula tunggal (alat CLI atau pustaka yang dilewati karena
// versi mayor, mis. fzf 0.75 -> 0.76). lab update apply menolak pustaka yang di-pin/diblokir atau bukan skip mayor.
func TestMajorAllowedScope(t *testing.T) {
	for _, tg := range []string{"npm:9router", "ripgrep", "fzf", "openssl@3", "python-cryptography"} {
		if !majorAllowed(tg) {
			t.Errorf("%s harus boleh meminta allow_major", tg)
		}
	}
	for _, tg := range []string{"lib:all", "mise:pnpm", "newver:php:8.6", "newver:mise:node@28", "x;id", ""} {
		if majorAllowed(tg) {
			t.Errorf("%s tidak boleh meminta allow_major", tg)
		}
	}
}
