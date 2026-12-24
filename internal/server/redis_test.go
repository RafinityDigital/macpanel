package server_test

import (
	"os"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Sebab yang sebenarnya (kata sandi tidak cocok, Redis masih memuat data, belum terpasang) harus sampai ke pengguna. Dulu semuanya menjadi
// "Redis tidak menjawab" atau "kunci tidak ada", padahal tindakannya berbeda-beda.
func TestRedisErrorsKeepTheirCause(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	o.Stepup()
	lab := func(body string) {
		t.Helper()
		if err := os.WriteFile(o.App.LabBin, []byte("#!/bin/sh\n"+body+"\n"), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	ask := map[string]func() (int, string){
		"info": func() (int, string) { return o.GetJSON("/api/redis/info?db=0") },
		"scan": func() (int, string) { return o.GetJSON("/api/redis/scan?db=0&pattern=*") },
		"get":  func() (int, string) { return o.Post("/api/redis/get", `{"db":"0","key":"a"}`) },
	}
	for name, do := range ask {
		lab(`echo "lab: Redis meminta kata sandi tetapi redis.env salah" >&2; exit 1`)
		if code, b := do(); code != 422 || !strings.Contains(b, "Redis meminta kata sandi") {
			t.Errorf("%s: sebabnya hilang: %d %s", name, code, b)
		}
		// traceback bukan pesan untuk pengguna
		lab(`printf 'Traceback (most recent call last):\n  File "x"\nValueError: y\n' >&2; exit 1`)
		if code, b := do(); code != 502 || strings.Contains(b, "Traceback") {
			t.Errorf("%s: traceback bocor: %d %s", name, code, b)
		}
		lab(`echo '{"ok":1}'`)
		if code, _ := do(); code != 200 {
			t.Errorf("%s: jawaban biasa: %d", name, code)
		}
	}
}
