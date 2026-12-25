package overview

import (
	"os"
	"regexp"
	"strings"
	"testing"
)

// Every finding code the server sends must have a translation of its title (.t) and detail (.d) in both UI languages; without it the alert falls back to the
// Indonesian text in the English interface.
func TestEveryFindingCodeHasUITranslations(t *testing.T) {
	re := regexp.MustCompile(`"((?:hw|net|exposure|login|task)\.[a-z]+(?:\.[a-z]+)*)"`)
	codes := map[string]bool{}
	for _, f := range []string{"../hardware/findings.go", "../netmon/netmon.go", "../exposure/exposure.go", "../auth/loginalerts.go", "../tasks/watch.go"} {
		b, err := os.ReadFile(f)
		if err != nil {
			t.Fatal(err)
		}
		for _, m := range re.FindAllStringSubmatch(string(b), -1) {
			codes[m[1]] = true
		}
	}
	if len(codes) < 15 {
		t.Fatalf("the scan found too few codes (%d): did the pattern change?", len(codes))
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
					t.Errorf("%s: the translation alert.%s%s is missing", lang, c, suf)
				}
			}
		}
	}
}
