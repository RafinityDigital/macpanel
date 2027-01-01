package updates

import (
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"testing"
	"time"
)

const sampleEN = `# Changelog

What changed.

## 1.8.0 (29 December 2026)

An opening
over two lines.

### New
- **Bold** and ` + "`code`" + `,
  going on here.
- Second, see [the guide](docs/guide.md) and ` + "`[a](b)`" + `

### Known limits
- One

## 1.7.0 (29 December 2026)

` + "```sh\ncd x && git pull\n## 9.9.9 is no heading here\n```" + `

### Added
- Old title

## 0.1.0 (first public release, macOS only)

Text.

## Development notes

- secret plans

## 0.0.9 (1 January 2026)
- never shown
`

func TestParseChangelog(t *testing.T) {
	got := ParseChangelog(strings.ReplaceAll(sampleEN, "\n", "\r\n"), "en")
	want := []Release{
		{"1.8.0", "2026-12-29", "", "en", []string{"An opening over two lines."}, []Section{
			{"new", "New", []string{"**Bold** and `code`, going on here.", "Second, see the guide and `[a](b)`"}},
			{"limits", "Known limits", []string{"One"}},
		}},
		{"1.7.0", "2026-12-29", "", "en", []string{"`cd x && git pull`", "`## 9.9.9 is no heading here`"}, []Section{{"new", "Added", []string{"Old title"}}}},
		{"0.1.0", "", "first public release, macOS only", "en", []string{"Text."}, []Section{}},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got  %+v\nwant %+v", got, want)
	}
	id := ParseChangelog("## 1.8.0 (9 Agustus 2026)\n### Baru\n- a\n### Diperbaiki\n- b\n### Lainnya\n- c\n### Kosong\n", "id")
	if len(id) != 1 || id[0].Date != "2026-08-09" || len(id[0].Sections) != 3 || id[0].Sections[1].Kind != "fixed" || id[0].Sections[2].Kind != "other" || id[0].Sections[2].Title != "Lainnya" {
		t.Fatalf("%+v", id)
	}
}

func TestADamagedChangelogCostsNoMoreThanItsContent(t *testing.T) {
	for name, text := range map[string]string{
		"empty": "", "binary": "\x00\xff\xfe\x00# 1.0", "no versions": "### New\n- a\n", "only a heading": "## ",
		"conflict": "<<<<<<< HEAD\n=======\n>>>>>>> x\n", "a date that is none": "## x.y (1 May 2026)\n- a\n",
	} {
		if got := ParseChangelog(text, "en"); len(got) != 0 {
			t.Errorf("%s: %+v", name, got)
		}
	}
	// A block that was never closed, a version that is there twice, another heading in between.
	got := ParseChangelog("## 3.0.0 (99 May 2026)\n```\nx\n## 2.0.0\n### New\n- a\n## Draft\n- hidden\n## 2.0.0\n- again\n## 1.0.0 (3 May 2026)\n- b\n", "en")
	var names []string
	for _, r := range got {
		names = append(names, r.Version+"|"+r.Date+"|"+r.Label)
	}
	if fmt.Sprint(names) != "[3.0.0||99 May 2026 2.0.0|| 1.0.0|2026-05-03|]" || strings.Contains(fmt.Sprint(got), "hidden") || strings.Contains(fmt.Sprint(got), "again") {
		t.Errorf("%v %+v", names, got)
	}
	// Text stays text, and what hides or turns text around is taken out.
	got = ParseChangelog("## 1.0.0\n- <img src=x onerror=alert(1)> \u202egnp.exe\x1b[31m\n", "en")
	if got[0].Sections == nil || len(got[0].Intro) != 1 || got[0].Intro[0] != "<img src=x onerror=alert(1)> gnp.exe[31m" {
		t.Errorf("%+v", got)
	}
	for name, text := range map[string]string{
		"versions": strings.Repeat("## 1.0.0\n", 50_000), "many versions": func() string {
			var b strings.Builder
			for i := range 5000 {
				fmt.Fprintf(&b, "## %d.%d.0\n- a\n", i/1000, i%1000)
			}
			return b.String()
		}(),
		"one item": "## 1.0.0\n- " + strings.Repeat("a\n", 2_000_000), "items": "## 1.0.0\n" + strings.Repeat("- a\n", 500_000), "sections": "## 1.0.0\n" + strings.Repeat("### New\n- a\n", 200_000),
		"brackets": "## 1.0.0\n- " + strings.Repeat("[", 1<<20), "a long line": "## 1.0.0\n- " + strings.Repeat("é", 1<<20),
	} {
		n, got := 0, []Release(nil)
		// A fraction of a second, also with the race detector. Joining a text again for each short line took nine.
		cheap(t, name, 5*time.Second, func() { got = ParseChangelog(text, "en") })
		for _, r := range got {
			n += len(r.Version)
			for _, s := range append(r.Sections, Section{Items: r.Intro}) {
				for _, i := range s.Items {
					n += len(i)
				}
			}
		}
		if n > 2*maxParts*maxParts+3*maxText || n == 0 {
			t.Errorf("%s: %d bytes came out", name, n)
		}
	}
}

func TestEachVersionFallsBackToTheOtherLanguage(t *testing.T) {
	files := map[string]string{"en": "## 1.2.0\n- c\n## 1.10.0\n- d\n## 1.0.0\n- a\n", "id": "## 1.2.0\n- x\n"}
	show := func(lang string, f map[string]string) string {
		s := ""
		for _, r := range notesIn(lang, f) {
			s += r.Version + r.Lang + " "
		}
		return s
	}
	for _, c := range []struct{ lang, want string }{{"id", "1.10.0en 1.2.0id 1.0.0en "}, {"en", "1.10.0en 1.2.0en 1.0.0en "}} {
		if got := show(c.lang, files); got != c.want {
			t.Errorf("%s: %q", c.lang, got)
		}
	}
	if got := show("id", map[string]string{"en": files["en"]}); got != "1.10.0en 1.2.0en 1.0.0en " {
		t.Errorf("without the Indonesian file: %q", got)
	}
	if got := show("en", nil); got != "" {
		t.Errorf("no files: %q", got)
	}
}

func TestReadChangelogsStaysInTheFolder(t *testing.T) {
	dir, repo := t.TempDir(), ""
	repo = filepath.Join(dir, "repo")
	if err := os.Mkdir(repo, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "key"), []byte("## 1.0.0\n- secret\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink("../key", filepath.Join(repo, "CHANGELOG.id.md")); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(repo, "CHANGELOG.md"), 0o700); err != nil {
		t.Fatal(err)
	}
	if got := readChangelogs(repo); len(got) != 0 {
		t.Errorf("%v", got)
	}
	if got := readChangelogs(filepath.Join(dir, "none")); len(got) != 0 {
		t.Errorf("%v", got)
	}
}

func TestVersionsCompareByReleaseThenCommits(t *testing.T) {
	up := []string{"0.9.9", "v1.0.0", "v1.0.0-2-gabc1234", "v1.0.0-10-gabc1234-dirty", "1.0.1", "v1.2.0", "v1.10.0", "v2.0"}
	for i, a := range up {
		for j, b := range up {
			if got, want := versionOf(a).cmp(versionOf(b)), slices.Compare([]int{i}, []int{j}); got != want {
				t.Errorf("%s with %s: %d", a, b, got)
			}
		}
	}
	if versionOf("v1.0.0-dirty").cmp(versionOf("1.0.0")) != 0 || versionOf("v2").ok || versionOf("dev").ok || versionOf("abc1234").ok || versionOf("v1.0.0-rc1").ok || versionOf("v99999.0").ok {
		t.Error("what counts as a version")
	}
}
