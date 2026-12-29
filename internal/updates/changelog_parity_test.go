package updates

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"testing"
)

var codeRE = regexp.MustCompile("`[^`]+`")

func codeIn(list []string) []string {
	out := []string{}
	for _, s := range list {
		out = append(out, codeRE.FindAllString(s, -1)...)
	}
	slices.Sort(out) // a translation can put them in another order
	return out
}

// headings finds what the parser would leave out without a word: a second-level heading that is no version, and a section that has no translation.
func headings(name, text string, titles []string) (bad []string) {
	for line := range strings.SplitSeq(text, "\n") {
		line = strings.TrimRight(line, " \t\r")
		if devNotesRE.MatchString(line) {
			break
		}
		if strings.HasPrefix(line, "## ") && !releaseRE.MatchString(line) {
			bad = append(bad, fmt.Sprintf("%s: %q is not \"## X.Y.Z (date)\"", name, line))
		}
		if s, ok := strings.CutPrefix(line, "### "); ok && !slices.Contains(titles, s) {
			bad = append(bad, fmt.Sprintf("%s: %q is not one of the section titles %q", name, line, titles))
		}
	}
	return bad
}

// differences says in what the two changelogs are not the same, apart from their language.
func differences(en, id string) []string {
	bad := headings("CHANGELOG.md", en, []string{"New", "Added", "Changed", "Fixed", "Security", "Known limits"})
	bad = append(bad, headings("CHANGELOG.id.md", id, []string{"Baru", "Berubah", "Diperbaiki", "Keamanan", "Batasan"})...)
	a, b := ParseChangelog(en, "en"), ParseChangelog(id, "id")
	names := func(list []Release) []string {
		out := []string{}
		for _, r := range list {
			out = append(out, r.Version)
		}
		return out
	}
	va, vb := names(a), names(b)
	if len(va) == 0 || len(vb) == 0 {
		return append(bad, fmt.Sprintf("CHANGELOG.md has %d versions, CHANGELOG.id.md has %d", len(va), len(vb)))
	}
	if !slices.Contains(vb, va[0]) {
		bad = append(bad, "the newest version "+va[0]+" is not in CHANGELOG.id.md")
	}
	if !slices.Contains(va, vb[0]) {
		bad = append(bad, "the newest version "+vb[0]+" is not in CHANGELOG.md")
	}
	if !slices.Equal(va, vb) {
		return append(bad, fmt.Sprintf("the versions differ:\n  CHANGELOG.md    %v\n  CHANGELOG.id.md %v", va, vb))
	}
	for i := range a {
		say := func(where string, x, y any) {
			if fmt.Sprint(x) != fmt.Sprint(y) {
				bad = append(bad, fmt.Sprintf("%s, %s:\n  CHANGELOG.md    %v\n  CHANGELOG.id.md %v", a[i].Version, where, x, y))
			}
		}
		kinds := func(r Release) (out []string) {
			for _, s := range r.Sections {
				out = append(out, s.Kind)
			}
			return out
		}
		say("date", a[i].Date, b[i].Date)
		say("paragraphs in the opening", len(a[i].Intro), len(b[i].Intro))
		say("code in the opening", codeIn(a[i].Intro), codeIn(b[i].Intro))
		say("sections", kinds(a[i]), kinds(b[i]))
		if !slices.Equal(kinds(a[i]), kinds(b[i])) {
			continue
		}
		for j, s := range a[i].Sections {
			other := b[i].Sections[j].Items
			say("number of items under "+s.Title, len(s.Items), len(other))
			for k := range min(len(s.Items), len(other)) {
				say(fmt.Sprintf("code in item %d under %s", k+1, s.Title), codeIn(s.Items[k:k+1]), codeIn(other[k:k+1]))
			}
		}
	}
	return bad
}

// Every version has its notes in both languages. A missing file is a failure as well, never a reason to skip.
func TestBothChangelogsSayTheSame(t *testing.T) {
	text := map[string]string{}
	for lang, name := range changelogs {
		b, err := os.ReadFile(filepath.Join("../..", name))
		if err != nil {
			t.Errorf("%s: %v", name, err)
		}
		if len(b) > maxChangelog {
			t.Errorf("%s is larger than %d bytes, so the panel does not read all of it", name, maxChangelog)
		}
		text[lang] = string(b)
	}
	if t.Failed() {
		return
	}
	for _, d := range differences(text["en"], text["id"]) {
		t.Error(d)
	}
}

func TestTheDifferencesBetweenTheChangelogsAreFound(t *testing.T) {
	const en = "# Changelog\n\n## 1.1.0 (2 May 2026)\n\nRun `x`.\n\n### New\n- One `a` and `b`\n- Two\n\n### Fixed\n- Three\n\n## 1.0.0 (first)\n\n### Known limits\n- Four\n\n## Development notes\n### Whatever\n"
	const id = "# Catatan perubahan\n\n## 1.1.0 (2 Mei 2026)\n\nJalankan `x`.\n\n### Baru\n- `b` lalu `a`\n- Dua\n\n### Diperbaiki\n- Tiga\n\n## 1.0.0 (pertama)\n\n### Batasan\n- Empat\n"
	if d := differences(en, id); len(d) != 0 {
		t.Fatalf("the same: %v", d)
	}
	for _, c := range []struct{ name, from, to, want string }{
		{"the newest version is missing", id[strings.Index(id, "## 1.1.0"):strings.Index(id, "## 1.0.0")], "", "the newest version 1.1.0 is not in CHANGELOG.id.md"},
		{"a newer version only in Indonesian", "## 1.1.0", "## 1.2.0 (3 Mei 2026)\n### Baru\n- x\n\n## 1.1.0", "the newest version 1.2.0 is not in CHANGELOG.md"},
		{"an older version is missing", id[strings.Index(id, "## 1.0.0"):], "", "the versions differ"},
		{"another date", "2 Mei", "3 Mei", "1.1.0, date"},
		{"sections in another order", "### Baru\n- `b` lalu `a`\n- Dua\n\n### Diperbaiki\n- Tiga", "### Diperbaiki\n- Tiga\n\n### Baru\n- `b` lalu `a`\n- Dua", "1.1.0, sections"},
		{"an item less", "- Dua\n", "", "number of items under New"},
		{"other code", "lalu `a`", "lalu `c`", "code in item 1 under New"},
		{"other code in the opening", "`x`", "`y`", "code in the opening"},
		{"an English title", "### Baru", "### New", "is not one of the section titles"},
		{"a heading that is no version", "## 1.0.0", "## v-1.0", "is not \"## X.Y.Z (date)\""},
		{"an empty file", id, "", "has 0"},
	} {
		if d := strings.Join(differences(en, strings.Replace(id, c.from, c.to, 1)), "\n"); !strings.Contains(d, c.want) {
			t.Errorf("%s: %q", c.name, d)
		}
	}
}
