package updates_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/testenv"
	"github.com/RafinityDigital/macpanel/internal/updates"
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

// Jaringan putus sebentar saat halaman dibuka: hasil "brew gagal dibaca" tidak boleh bertahan setengah jam.
func TestAPartlyFailedCheckIsRetriedSoon(t *testing.T) {
	o := testenv.NewOpsEnv(t, "")
	list := filepath.Join(o.Home, "list")
	put := func(s string) {
		if err := os.WriteFile(list, []byte(s), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(o.App.LabBin, []byte("#!/bin/sh\ncat "+list+"\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	put(`{"items":[],"pins":[],"errors":["homebrew"]}`)
	if _, b := o.GetJSON("/api/updates"); !strings.Contains(b, `"homebrew"`) {
		t.Fatalf("persiapan: %s", b)
	}
	put(`{"items":[],"pins":[],"errors":[]}`)
	if _, b := o.GetJSON("/api/updates"); !strings.Contains(b, `"homebrew"`) {
		t.Fatalf("dalam 2 menit hasilnya dipakai ulang, tidak memeriksa jaringan tiap klik: %s", b)
	}
	o.Now = o.Now.Add(3 * time.Minute)
	if _, b := o.GetJSON("/api/updates"); strings.Contains(b, `"homebrew"`) {
		t.Fatalf("setelah jaringan kembali: %s", b)
	}
	put(`{"items":[],"pins":[],"errors":["mise"]}`)
	o.Now = o.Now.Add(20 * time.Minute)
	if _, b := o.GetJSON("/api/updates"); strings.Contains(b, `"mise"`) {
		t.Fatalf("hasil utuh tetap dipakai 30 menit: %s", b)
	}
}
