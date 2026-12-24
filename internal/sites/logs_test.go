package sites

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/core"
)

// Log yang tidak bisa dibaca bukan log kosong: UI menampilkan daftar kosong sebagai "Tidak ada error untuk situs ini".
func TestLogsUnreadableIsNotEmpty(t *testing.T) {
	if os.Geteuid() == 0 {
		t.Skip("root membaca berkas 0000")
	}
	d := t.TempDir()
	a := &core.App{SitesDir: d, LogDir: d, ErrLog: filepath.Join(d, "error.log"), TLD: "lab"}
	if err := os.WriteFile(a.SiteFile("toko"), nil, 0o600); err != nil {
		t.Fatal(err)
	}
	status := func(kind string) int {
		r := httptest.NewRequest(http.MethodGet, "/api/sites/toko/logs?kind="+kind, nil)
		r.SetPathValue("name", "toko")
		w := httptest.NewRecorder()
		Logs(a, w, r, nil)
		return w.Code
	}
	for _, kind := range []string{"access", "error"} {
		if got := status(kind); got != 200 {
			t.Errorf("%s: berkas belum ada harus 200 dan kosong, dapat %d", kind, got)
		}
	}
	for _, f := range []string{a.ErrLog, filepath.Join(d, "toko.log")} {
		if err := os.WriteFile(f, []byte("x\n"), 0o000); err != nil {
			t.Fatal(err)
		}
	}
	for _, kind := range []string{"access", "error"} {
		if got := status(kind); got != 500 {
			t.Errorf("%s: berkas tanpa izin baca harus 500, dapat %d", kind, got)
		}
	}
}
