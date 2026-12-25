package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Every log goes through one viewer with copy and download, so the same line must be masked the same way wherever it is read.
func TestEveryLogRouteMasksSecrets(t *testing.T) {
	const line = `\033[31mlocal.ERROR\033[0m: sign-in failed {"email":"budi@contoh.example","password":"HUSH1","ok":false} mysql://toko:HUSH2@127.0.0.1/toko token=HUSH3`
	o := testenv.NewOpsEnv(t, `printf '== /srv/log/x.log\n`+line+`\nnext line\n'`)
	for _, url := range []string{
		"/api/tasks/worker/kerja/logs", "/api/tasks/job/kerja/logs", "/api/services/nginx/logs", "/api/services/php-8.4/logs",
		"/api/docker/containers/toko-app/logs", "/api/docker/compose/proj/logs",
	} {
		code, body := o.GetJSON(url + "?n=100")
		if code != 200 || !strings.Contains(body, "next line") {
			t.Errorf("%s: %d %s", url, code, body)
			continue
		}
		if strings.Contains(body, "HUSH") || strings.Contains(body, "[31m") {
			t.Errorf("%s shows a secret or a terminal colour: %s", url, body)
		}
		for _, keep := range []string{"sign-in failed", `\"ok\":false`, "budi@contoh.example", "127.0.0.1/toko"} {
			if !strings.Contains(body, keep) {
				t.Errorf("%s lost %q: %s", url, keep, body)
			}
		}
	}
}
