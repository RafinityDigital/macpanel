package server_test

import (
	"testing"

	"github.com/RafinityDigital/macpanel/internal/system"
	"github.com/RafinityDigital/macpanel/internal/testenv"
)

// Panel baru dimulai (mis. sesudah deploy) dan aksi pertamanya mengeluarkan disk: daftar disk belum pernah dibaca, jadi dulu tidak ada yang dicatat
// dan lima menit kemudian lonceng serta ponsel mendapat "disk hilang".
func TestTheFirstReleaseAfterARestartIsRemembered(t *testing.T) {
	o := testenv.NewOpsEnv(t, `case "$1 $2" in
"sys volumes") if [ -f "$(dirname "$0")/lepas" ]; then printf '{"volumes":[{"name":"M","mount":"/System/Volumes/Data"}]}'; else printf '{"volumes":[{"name":"M","mount":"/System/Volumes/Data"},{"name":"U","mount":"/Volumes/U"}]}'; fi;;
"sys drive") touch "$(dirname "$0")/lepas"; echo ok;;
*) echo ok;; esac`)
	o.Stepup()
	c, b := o.Post("/api/sys/drive", `{"action":"eject","id":"disk5s1"}`)
	if c != 202 {
		t.Fatalf("eject: %d %s", c, b)
	}
	o.WaitJob(testenv.JobID(t, b))
	if m := system.ReleasedVolumes(o.App); len(m) != 1 || m["/Volumes/U"] == 0 {
		t.Fatalf("yang dilepas harus dicatat: %v", m)
	}
}
