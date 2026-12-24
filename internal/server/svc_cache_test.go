package server_test

import (
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/testenv"
)

const fakeSvc = `case "$1 $2" in
"service list") printf '[{"id":"nginx","label":"nginx","group":"Web","kind":"brew","version":"1","state":"running","installed":true,"ctl":true,"optional":false,"desc":"","has_log":true,"autostart":null}]';;
*) echo "ok $1 $2";; esac`

func listCalls(o interface{ Calls() string }) int {
	return strings.Count(o.Calls(), "CALL:[service][list]")
}

// Daftar layanan dibaca satu kali untuk /api/services dan /api/alerts sekaligus; aksi mutasi membuatnya dibaca ulang.
func TestServiceListIsSharedAndInvalidatedByMutation(t *testing.T) {
	o := testenv.NewOpsEnv(t, fakeSvc)
	for i := 0; i < 3; i++ {
		if c, b := o.GetJSON("/api/services"); c != 200 || !strings.Contains(b, `"nginx"`) {
			t.Fatalf("services: %d %s", c, b)
		}
	}
	if c, _ := o.GetJSON("/api/alerts"); c != 200 {
		t.Fatalf("alerts: %d", c)
	}
	if n := listCalls(o); n != 1 {
		t.Fatalf("4 permintaan harus memakai 1 pembacaan lab, dapat %d", n)
	}
	if c, b := o.Post("/api/services/nginx/start", "{}"); c != 200 {
		t.Fatalf("start: %d %s", c, b)
	}
	o.GetJSON("/api/services")
	if n := listCalls(o); n != 2 {
		t.Fatalf("setelah aksi mutasi daftar harus dibaca ulang (2 pembacaan), dapat %d", n)
	}
}
