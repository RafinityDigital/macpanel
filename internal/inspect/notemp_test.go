//go:build no_fs_access

package inspect

import (
	"os"
	"strings"
	"testing"
)

// Built the way a release is built, the engine never writes what was sent to a file, not even an upload for a moment. This test leaves it no place to do so.
func TestNothingIsWrittenToATemporaryFile(t *testing.T) {
	dir := folder(t)
	t.Setenv("TMPDIR", dir)
	if err := os.Chmod(dir, 0o500); err != nil { //nolint:gosec // a folder has to be opened
		t.Fatal(err)
	}
	e, err := newEngine("common", markers...)
	if err != nil {
		t.Fatal(err)
	}
	defer e.close()
	kindT, body := upload("berkas", "foto.jpg", "image/jpeg", []byte(strings.Repeat("isi", 30000)))
	r := request("POST", "/unggah", kindT, body)
	if v, err := e.inspect(r, "", []byte(body), nil); err != nil || v.score != 0 {
		t.Errorf("an upload was not looked at, because there was no place for a file: %v %+v", err, v)
	}
}
