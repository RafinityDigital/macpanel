package overview

import (
	"os"
	"regexp"
	"strings"
	"testing"
)

// Setiap kode temuan yang dikirim server harus punya terjemahan judul (.t) dan rincian (.d) di kedua bahasa UI;
// tanpa ini peringatan jatuh ke teks Indonesia di antarmuka English.
func TestEveryFindingCodeHasUITranslations(t *testing.T) {
	re := regexp.MustCompile(`"((?:hw|net|exposure|login)\.[a-z]+(?:\.[a-z]+)*)"`)
	codes := map[string]bool{}
	for _, f := range []string{"../hardware/findings.go", "../netmon/netmon.go", "../exposure/exposure.go", "../auth/loginalerts.go"} {
		b, err := os.ReadFile(f)
		if err != nil {
			t.Fatal(err)
		}
		for _, m := range re.FindAllStringSubmatch(string(b), -1) {
			codes[m[1]] = true
		}
	}
	if len(codes) < 15 {
		t.Fatalf("pemindaian kode terlalu sedikit (%d): pola berubah?", len(codes))
	}
	for _, lang := range []string{"id", "en"} {
		b, err := os.ReadFile("../../ui/src/i18n/locales/parts/server." + lang + ".ts")
		if err != nil {
			t.Fatal(err)
		}
		src := string(b)
		for c := range codes {
			for _, suf := range []string{".t", ".d"} {
				if !strings.Contains(src, `"alert.`+c+suf+`"`) {
					t.Errorf("%s: terjemahan alert.%s%s tidak ada", lang, c, suf)
				}
			}
		}
	}
}
