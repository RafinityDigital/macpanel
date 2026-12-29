package updates

import (
	"cmp"
	"fmt"
	"io"
	"os"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"unicode"
)

// The release notes, read from CHANGELOG.md (English) and CHANGELOG.id.md (Indonesian). This is the only parser: the UI gets parts of plain text, in which
// **bold** and `code` are the only marks. The files come from a git repository, so they can be damaged or huge, and that may cost no more than their content.

const (
	maxChangelog = 1 << 20
	maxReleases  = 300
	maxParts     = 200  // sections in a version, items in a section, paragraphs in an opening
	maxText      = 4000 // characters in one item
)

// changelogs: the file per language, in the installed code and at any commit (NOTES in cli/labcli/selfupdate.py).
var changelogs = map[string]string{"id": "CHANGELOG.id.md", "en": "CHANGELOG.md"}

// Release: the notes of one version. Date is YYYY-MM-DD; when the file has something else there, that is in Label. Lang is the language of the text.
type Release struct {
	Version  string    `json:"version"`
	Date     string    `json:"date"`
	Label    string    `json:"label"`
	Lang     string    `json:"lang"`
	Intro    []string  `json:"intro"`
	Sections []Section `json:"sections"`
}

// Section: Kind is a code that the UI translates, or "other" with the title from the file.
type Section struct {
	Kind  string   `json:"kind"`
	Title string   `json:"title"`
	Items []string `json:"items"`
}

const otherKind = "other"

var (
	releaseRE  = regexp.MustCompile(`^## \[?v?(\d{1,4}(?:\.\d{1,4}){1,3})\]?(?:\s+\((.{1,200})\))?$`)
	dateRE     = regexp.MustCompile(`^(\d{1,2}) ([A-Za-z]+) (\d{4})$`)
	linkRE     = regexp.MustCompile(`\[([^\[\]]{1,300})\]\([^()\s]{1,300}\)`)
	devNotesRE = regexp.MustCompile(`(?i)^## (development notes|catatan pengembangan)$`)

	sectionKinds = map[string]string{
		"new": "new", "added": "new", "changed": "changed", "fixed": "fixed", "security": "security", "known limits": "limits",
		"baru": "new", "berubah": "changed", "diperbaiki": "fixed", "keamanan": "security", "batasan": "limits",
	}
	months = map[string]int{
		"january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
		"januari": 1, "februari": 2, "maret": 3, "mei": 5, "juni": 6, "juli": 7, "agustus": 8, "oktober": 10, "desember": 12,
	}
)

// ParseChangelog gives the versions in the order of the file.
func ParseChangelog(text, lang string) []Release {
	if len(text) > maxChangelog {
		text = text[:maxChangelog]
	}
	text = strings.Map(func(r rune) rune {
		if r != '\n' && r != '\t' && (unicode.IsControl(r) || unicode.Is(unicode.Cf, r)) {
			return -1
		}
		return r
	}, strings.ToValidUTF8(text, ""))
	out := []Release{}
	seen := map[string]bool{}
	var rel *Release // nil = the text here belongs to no version
	var sec *Section
	fenced, open := false, false // open: the next line goes on with the last item or paragraph
	add := func(s string, fresh bool) {
		list := &rel.Intro
		if sec != nil {
			list = &sec.Items
		}
		if n := len(*list); open && !fresh && n > 0 {
			if len((*list)[n-1]) >= maxText { // before joining: a file of short lines only would copy this text again for each of them
				return
			}
			s = (*list)[n-1] + " " + s
			*list = (*list)[:n-1]
		}
		if len(*list) < maxParts {
			*list = append(*list, cutText(s))
		}
		open = true
	}
lines:
	for line := range strings.SplitSeq(text, "\n") {
		line = strings.TrimRight(line, " \t")
		body := strings.TrimSpace(line)
		m := releaseRE.FindStringSubmatch(line)
		switch {
		case m != nil: // also inside a block of commands: one that was never closed must not swallow the rest
			fenced, open, rel, sec = false, false, nil, nil
			if len(out) == maxReleases {
				break lines
			}
			if seen[m[1]] {
				continue
			}
			seen[m[1]] = true
			out = append(out, Release{Version: m[1], Lang: lang, Intro: []string{}, Sections: []Section{}})
			rel = &out[len(out)-1]
			if rel.Date = isoDate(m[2]); rel.Date == "" {
				rel.Label = m[2]
			}
		case strings.HasPrefix(body, "```"):
			fenced, open = !fenced, false
		case fenced:
			if rel != nil && body != "" {
				add("`"+strings.ReplaceAll(body, "`", "'")+"`", true)
			}
		case devNotesRE.MatchString(line):
			break lines
		case strings.HasPrefix(line, "## "), strings.HasPrefix(line, "# "):
			rel, sec, open = nil, nil, false
		case rel == nil:
		case strings.HasPrefix(line, "### "):
			title := cutText(strings.TrimSpace(line[4:]))
			kind := sectionKinds[strings.ToLower(title)]
			if kind == "" {
				kind = otherKind
			}
			if len(rel.Sections) < maxParts {
				rel.Sections = append(rel.Sections, Section{Kind: kind, Title: title, Items: []string{}})
			}
			sec, open = &rel.Sections[len(rel.Sections)-1], false
		case body == "":
			open = false
		case strings.HasPrefix(body, "- "), strings.HasPrefix(body, "* "):
			add(strings.TrimSpace(body[2:]), true)
		default:
			add(body, false)
		}
	}
	for i := range out {
		plainLinks(out[i].Intro)
		for _, s := range out[i].Sections {
			plainLinks(s.Items)
		}
		out[i].Sections = slices.DeleteFunc(out[i].Sections, func(s Section) bool { return len(s.Items) == 0 })
	}
	return out
}

// plainLinks keeps only the words of a link: most of them point at files in the repository, and the page shows text.
func plainLinks(list []string) {
	for i, s := range list {
		parts := strings.Split(s, "`")
		for j := 0; j < len(parts); j += 2 {
			parts[j] = linkRE.ReplaceAllString(parts[j], "$1")
		}
		list[i] = strings.Join(parts, "`")
	}
}

func cutText(s string) string {
	if r := []rune(s); len(r) > maxText {
		return string(r[:maxText]) + "…"
	}
	return s
}

func isoDate(s string) string {
	m := dateRE.FindStringSubmatch(s)
	if m == nil || months[strings.ToLower(m[2])] == 0 {
		return ""
	}
	day, _ := strconv.Atoi(m[1])
	if day < 1 || day > 31 {
		return ""
	}
	return fmt.Sprintf("%s-%02d-%02d", m[3], months[strings.ToLower(m[2])], day)
}

// notesIn merges both languages: each version in lang when that file has it, otherwise in the other language, which its Lang tells.
func notesIn(lang string, files map[string]string) []Release {
	other := map[string]string{"id": "en", "en": "id"}[lang]
	out := ParseChangelog(files[lang], lang)
	have := map[string]bool{}
	for _, r := range out {
		have[r.Version] = true
	}
	for _, r := range ParseChangelog(files[other], other) {
		if !have[r.Version] {
			out = append(out, r)
		}
	}
	slices.SortStableFunc(out, func(a, b Release) int { return versionOf(b.Version).cmp(versionOf(a.Version)) })
	return out
}

// readChangelogs: the notes that came with the installed code. A file that is missing, or is no ordinary file, is empty.
func readChangelogs(repo string) map[string]string {
	out := map[string]string{}
	root, err := os.OpenRoot(repo)
	if err != nil {
		return out
	}
	defer func() { _ = root.Close() }()
	for lang, name := range changelogs {
		if fi, err := root.Stat(name); err != nil || !fi.Mode().IsRegular() {
			continue
		}
		if f, err := root.Open(name); err == nil {
			b, _ := io.ReadAll(io.LimitReader(f, maxChangelog))
			out[lang] = string(b)
			_ = f.Close()
		}
	}
	return out
}

// ---- comparing versions

// release is a version by the rule of scripts/version.sh: the numbers of the nearest release and how many commits came after it.
type release struct {
	ok   bool // false: "dev", or a commit without a release before it. Nothing can be said about what is older or newer.
	nums [4]int
	more int
}

var buildRE = regexp.MustCompile(`^v?(\d{1,4}(?:\.\d{1,4}){1,3})(?:-(\d{1,6})-g[0-9a-f]{4,40})?(?:-dirty)?$`)

func versionOf(s string) release {
	m := buildRE.FindStringSubmatch(s)
	if m == nil {
		return release{}
	}
	r := release{ok: true}
	for i, n := range strings.Split(m[1], ".") {
		r.nums[i], _ = strconv.Atoi(n)
	}
	r.more, _ = strconv.Atoi(m[2])
	return r
}

// base: the release itself, without the commits after it.
func (r release) base() release { r.more = 0; return r }

func (r release) cmp(o release) int {
	if c := slices.Compare(r.nums[:], o.nums[:]); c != 0 {
		return c
	}
	return cmp.Compare(r.more, o.more)
}
