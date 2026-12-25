//go:build darwin

package qr

import (
	"encoding/json"
	"fmt"
	"image"
	"image/color"
	"image/png"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// decodeJS reads each picture with the QR detector that ships with macOS and prints one text per line.
const decodeJS = `ObjC.import('CoreImage');
function run(files) {
  const d = $.CIDetector.detectorOfTypeContextOptions('CIDetectorTypeQRCode', $(), $({ CIDetectorAccuracy: 'CIDetectorAccuracyHigh' }));
  return files.map((f) => {
    const got = d.featuresInImage($.CIImage.imageWithContentsOfURL($.NSURL.fileURLWithPath(f)));
    return Number(got.count) === 1 ? ObjC.unwrap(got.objectAtIndex(0).messageString) : 'read ' + got.count + ' codes';
  }).join('\n');
}`

// draw paints black on white with a margin of 4 modules, as the panel does.
func draw(t *testing.T, path string, c Code) {
	t.Helper()
	const px = 6
	n := (len(c) + 2*Quiet) * px
	im := image.NewGray(image.Rect(0, 0, n, n))
	for y := range n {
		for x := range n {
			cx, cy := x/px-Quiet, y/px-Quiet
			if !(cx >= 0 && cy >= 0 && cx < len(c) && cy < len(c) && c[cy][cx]) {
				im.SetGray(x, y, color.Gray{Y: 255})
			}
		}
	}
	f, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	if err := png.Encode(f, im); err != nil {
		t.Fatal(err)
	}
}

// TestProveWithTheScannerOfMacOS writes testdata/proven.json again, and only when every code is read correctly. Run it after changing the encoder on
// purpose: QR_PROVE=1 go test ./internal/qr -run Prove
func TestProveWithTheScannerOfMacOS(t *testing.T) {
	if os.Getenv("QR_PROVE") != "1" {
		t.Skip("only with QR_PROVE=1")
	}
	dir := t.TempDir()
	script := filepath.Join(dir, "decode.js")
	if err := os.WriteFile(script, []byte(decodeJS), 0o600); err != nil {
		t.Fatal(err)
	}
	var p proven
	var texts, files []string
	add := func(text string) Code {
		c, _ := Encode(text)
		f := filepath.Join(dir, fmt.Sprintf("%03d.png", len(files)))
		draw(t, f, c)
		texts, files = append(texts, text), append(files, f)
		return c
	}
	for _, name := range []string{"abc", "admin", "nama-dua-belas", "nama_dua_puluh_huruf", strings.Repeat("a", 32)} {
		for _, tail := range []string{"", "&algorithm=SHA1&digits=6&period=30"} {
			u := "otpauth://totp/panel:" + name + "?secret=" + strings.Repeat("CONTOH22", 4) + "&issuer=panel" + tail
			p.URIs = append(p.URIs, provenURI{u, add(u).Rows()})
		}
	}
	for _, n := range capacity {
		p.Versions = append(p.Versions, digest(add(filler(n))))
	}
	out, err := exec.Command("/usr/bin/osascript", append([]string{"-l", "JavaScript", script}, files...)...).CombinedOutput()
	if err != nil {
		t.Fatalf("osascript: %v %s", err, out)
	}
	got := strings.Split(strings.TrimSuffix(string(out), "\n"), "\n")
	if len(got) != len(texts) {
		t.Fatalf("%d results for %d codes: %.300s", len(got), len(texts), out)
	}
	for i := range texts {
		if got[i] != texts[i] {
			t.Errorf("code %d (%d bytes) was read as %.80q", i, len(texts[i]), got[i])
		}
	}
	if t.Failed() {
		return
	}
	b, _ := json.MarshalIndent(p, "", " ")
	if err := os.MkdirAll(filepath.Dir(provenFile), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(provenFile, append(b, '\n'), 0o644); err != nil {
		t.Fatal(err)
	}
	t.Logf("%d codes read correctly", len(texts))
}
