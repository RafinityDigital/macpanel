package updates_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/roqianjas/macpanel/internal/testenv"
	"github.com/roqianjas/macpanel/internal/updates"
)

// Cek pembaruan yang sudah membaca daftar lama lalu selesai SETELAH sebuah pembaruan rampung tidak boleh menyimpan daftar lama itu:
// halaman Pembaruan akan menawarkan paket yang baru saja dipasang selama 30 menit.
func TestCheckStartedBeforeAnUpdateIsNotCached(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	list, started, gate := filepath.Join(o.Home, "list"), filepath.Join(o.Home, "started"), filepath.Join(o.Home, "gate")
	row := `{"items":[{"kind":"tool","source":"homebrew","name":"jq","from":"1.0","to":"1.1","major":false,"target":"jq"}],"pins":[],"errors":[]}`
	if err := os.WriteFile(list, []byte(row), 0o600); err != nil {
		t.Fatal(err)
	}
	lab := "#!/bin/sh\nout=$(cat " + list + ")\ntouch " + started + "\nwhile [ ! -e " + gate + " ]; do sleep 0.02; done\nprintf '%s' \"$out\"\n"
	if err := os.WriteFile(o.App.LabBin, []byte(lab), 0o755); err != nil {
		t.Fatal(err)
	}
	slow := make(chan string)
	go func() { _, b := o.GetJSON("/api/updates"); slow <- b }()
	for i := 0; i < 200; i++ {
		if _, err := os.Stat(started); err == nil {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	// pembaruan selesai: daftar berubah, cache dibuang
	_ = os.WriteFile(list, []byte(`{"items":[],"pins":[],"errors":[]}`), 0o600)
	updates.ForgetCheck(o.App)
	_ = os.WriteFile(gate, nil, 0o600)
	if b := <-slow; !strings.Contains(b, `"jq"`) {
		t.Fatalf("persiapan tes salah, cek lama harus melihat daftar lama: %s", b)
	}
	if _, b := o.GetJSON("/api/updates"); strings.Contains(b, `"jq"`) {
		t.Fatalf("daftar lama tersimpan setelah pembaruan selesai: %s", b)
	}
}
