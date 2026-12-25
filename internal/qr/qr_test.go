package qr

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"strings"
	"testing"
)

// proven holds matrices that the QR detector of macOS has read back correctly (see prove_test.go), so these tests only have to compare.
type proven struct {
	URIs     []provenURI `json:"uris"`
	Versions []string    `json:"versions"` // sha256 of the matrices of versions 1 to 40, each filled to capacity
}

type provenURI struct {
	Text string   `json:"text"`
	Rows []string `json:"rows"`
}

const provenFile = "testdata/proven.json"

func digest(c Code) string {
	h := sha256.Sum256([]byte(strings.Join(c.Rows(), "\n")))
	return hex.EncodeToString(h[:])
}

// capacity is the largest number of bytes per version at error correction level M (ISO/IEC 18004, table 7).
var capacity = [40]int{14, 26, 42, 62, 84, 106, 122, 152, 180, 213, 251, 287, 331, 362, 412, 450, 504, 560, 624, 666, 711, 779, 857, 911, 997, 1059, 1125, 1190, 1264, 1370, 1452, 1538, 1628, 1722, 1809, 1911, 1989, 2099, 2213, 2331}

// filler returns n bytes of text with every kind of byte that a URI uses.
func filler(n int) string {
	return strings.Repeat("otpauth://totp/panel:admin?x=0123456789&y=ABCDEFGHIJKLMNOPQRSTUVWXYZ ", n/60+1)[:n]
}

func TestCodesProvenByAScannerStayTheSame(t *testing.T) {
	b, err := os.ReadFile(provenFile)
	if err != nil {
		t.Fatal(err)
	}
	var p proven
	if err := json.Unmarshal(b, &p); err != nil || len(p.URIs) < 5 || len(p.Versions) != 40 {
		t.Fatalf("incomplete test data: %v, %d URIs, %d versions", err, len(p.URIs), len(p.Versions))
	}
	for _, u := range p.URIs {
		c, ok := Encode(u.Text)
		if !ok || strings.Join(c.Rows(), "\n") != strings.Join(u.Rows, "\n") {
			t.Errorf("%d bytes: the matrix differs from the one proven readable (fits: %v)", len(u.Text), ok)
		}
	}
	for i, want := range p.Versions {
		if c, ok := Encode(filler(capacity[i])); !ok || digest(c) != want {
			t.Errorf("version %d: the matrix differs from the one proven readable (fits: %v)", i+1, ok)
		}
	}
}

func TestTheSmallestVersionThatFitsIsUsed(t *testing.T) {
	for i, n := range capacity {
		c, ok := Encode(filler(n))
		if !ok || len(c) != 21+4*i {
			t.Fatalf("%d bytes must fit version %d (%d modules): %d modules, fits: %v", n, i+1, 21+4*i, len(c), ok)
		}
		if c, ok := Encode(filler(n + 1)); i < 39 && (!ok || len(c) != 25+4*i) {
			t.Fatalf("%d bytes must move to version %d: %d modules, fits: %v", n+1, i+2, len(c), ok)
		}
	}
	if c, ok := Encode(filler(capacity[39] + 1)); ok || c != nil {
		t.Fatal("text that does not fit must be refused, not cut off")
	}
}

// Read back from the text: half blocks, a white margin of 4 modules, and explicit colours so that a dark terminal does not invert them.
func TestTerminalDrawsTheSameCodeWithItsMargin(t *testing.T) {
	c, _ := Encode(filler(79))
	n := len(c) + 8
	lines := strings.Split(strings.TrimSuffix(c.Terminal(), "\n"), "\n")
	if len(lines) != (n+1)/2 {
		t.Fatalf("%d lines, want %d", len(lines), (n+1)/2)
	}
	for i, ln := range lines {
		body, ok := strings.CutPrefix(ln, "\x1b[38;5;16;48;5;231m")
		body, ok2 := strings.CutSuffix(body, "\x1b[0m")
		if cells := []rune(body); !ok || !ok2 || len(cells) != n {
			t.Fatalf("line %d: %d cells, colour opened %v and closed %v", i, len(cells), ok, ok2)
		}
		for x, r := range []rune(body) {
			for half, black := range []bool{strings.ContainsRune("▀█", r), strings.ContainsRune("▄█", r)} {
				cx, cy := x-4, 2*i+half-4
				inside := cx >= 0 && cy >= 0 && cx < len(c) && cy < len(c)
				if black != (inside && c[cy][cx]) {
					t.Fatalf("module (%d,%d) drawn as %v", cx, cy, black)
				}
			}
		}
	}
}
