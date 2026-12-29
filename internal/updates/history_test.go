package updates

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
)

func rels(versions ...string) []Release {
	out := []Release{}
	for _, v := range versions {
		out = append(out, Release{Version: v, Intro: []string{}, Sections: []Section{}})
	}
	return out
}

// draw writes a list as "version state [installs] !attempts".
func draw(list []Entry) string {
	out := []string{}
	for _, e := range list {
		s := e.Version
		if e.State != "" {
			s += " " + e.State
		}
		for _, i := range e.Installs {
			s += fmt.Sprintf(" [%d %s]", i.At, i.Version)
		}
		for _, x := range e.Attempts {
			s += fmt.Sprintf(" !%d %s %s", x.At, x.To, x.Result)
		}
		out = append(out, s)
	}
	return strings.Join(out, "\n")
}

func TestTimeline(t *testing.T) {
	ran := func(at int64, v string) store.PanelVersion {
		return store.PanelVersion{At: at, Version: v, Result: "ok"}
	}
	fail := func(at int64, from, to, result string) store.PanelVersion {
		return store.PanelVersion{At: at, Version: to, From: from, Result: result, Run: at}
	}
	for _, c := range []struct {
		name             string
		running          string
		installed, newer []Release
		rows             []store.PanelVersion
		news, history    string
	}{
		{"nothing recorded and no files", "v1.7.0", nil, nil, nil, "", "1.7.0 now"},
		{"the latest version, one that was skipped, and one from before the history", "v1.7.0", rels("1.7.0", "1.6.0", "1.5.0", "1.4.0"), nil, []store.PanelVersion{ran(10, "v1.5.0"), ran(20, "v1.7.0")},
			"", "1.7.0 now [20 v1.7.0]\n1.6.0 skipped\n1.5.0 installed [10 v1.5.0]\n1.4.0"},
		{"several versions behind", "v1.5.0", rels("1.5.0"), rels("1.8.0", "1.7.0", "1.5.0", "1.4.0"), []store.PanelVersion{ran(10, "v1.5.0")}, "1.8.0 skipped\n1.7.0 skipped", "1.5.0 now [10 v1.5.0]"},
		{"an update that failed belongs to the version that stayed", "v1.7.0", rels("1.7.0", "1.6.0"), nil, []store.PanelVersion{ran(10, "v1.6.0"), fail(12, "v1.6.0", "v1.7.0", "failed"), fail(11, "v1.6.0", "v1.7.0", "cut"), ran(20, "v1.7.0")},
			"", "1.7.0 now [20 v1.7.0]\n1.6.0 installed [10 v1.6.0] !12 v1.7.0 failed !11 v1.7.0 cut"},
		{"back to an older version", "v1.6.0", rels("1.6.0", "1.5.0"), rels("1.7.0", "1.6.0"), []store.PanelVersion{ran(10, "v1.6.0"), ran(20, "v1.7.0"), ran(30, "v1.6.0")},
			"1.7.0 installed [20 v1.7.0]", "1.6.0 now [30 v1.6.0] [10 v1.6.0]\n1.5.0"},
		{"back to an older version, without knowing the newer one", "v1.6.0", rels("1.6.0"), nil, []store.PanelVersion{ran(20, "v1.7.0"), ran(30, "v1.6.0")}, "", "1.7.0 installed [20 v1.7.0]\n1.6.0 now [30 v1.6.0]"},
		{"commits after a release", "v1.7.0-2-gabc1234-dirty", rels("1.8.0", "1.7.0", "1.6.0"), nil, []store.PanelVersion{ran(10, "v1.7.0"), ran(20, "v1.7.0-2-gabc1234-dirty")},
			"", "1.7.0 now [20 v1.7.0-2-gabc1234-dirty] [10 v1.7.0]\n1.6.0"},
		{"the code is newer than the panel", "v1.6.0", rels("1.7.0", "1.6.0"), nil, []store.PanelVersion{ran(10, "v1.6.0")}, "", "1.6.0 now [10 v1.6.0]"},
		{"a version that is in no file", "v1.7.0", rels("1.7.0", "1.5.0"), nil, []store.PanelVersion{ran(10, "v1.6.5"), ran(20, "v1.7.0")}, "", "1.7.0 now [20 v1.7.0]\n1.6.5 installed [10 v1.6.5]\n1.5.0"},
		{"without release numbers", "dev", rels("1.7.0", "1.6.0"), rels("1.8.0"), []store.PanelVersion{ran(10, "v1.6.0"), ran(20, "abc1234"), ran(30, "dev")}, "", "1.7.0 skipped\ndev now [30 dev]\nabc1234 installed [20 abc1234]\n1.6.0 installed [10 v1.6.0]"},
		{"a clock that was ahead, and one that was set back", "v1.7.0", rels("1.7.0", "1.6.0", "1.5.0"), nil, []store.PanelVersion{ran(50, "v1.5.0"), ran(999, "v1.6.0"), ran(20, "v1.7.0")}, "", "1.7.0 now [20 v1.7.0]\n1.6.0 installed [0 v1.6.0]\n1.5.0 installed [50 v1.5.0]"},
	} {
		news, history := timeline(c.running, c.installed, c.newer, c.rows, 100)
		if draw(news) != c.news || draw(history) != c.history {
			t.Errorf("%s:\nnews\n%s\nhistory\n%s", c.name, draw(news), draw(history))
		}
	}
	var many []store.PanelVersion
	for i := range int64(500) {
		many = append(many, ran(i, fmt.Sprintf("v1.7.0-%d-gabc1234", i)))
	}
	if _, h := timeline("v1.7.0-499-gabc1234", rels("1.7.0"), nil, many, 1000); len(h) != 1 || len(h[0].Installs) != maxPerEntry || h[0].Installs[0].At != 499 {
		t.Errorf("many builds: %.300s", draw(h))
	}
}

func TestVersionsInLog(t *testing.T) {
	home := t.TempDir()
	log := filepath.Join(home, "Library/Logs/panel.log")
	if err := os.MkdirAll(filepath.Dir(log), 0o700); err != nil {
		t.Fatal(err)
	}
	now := time.Date(2026, 12, 29, 12, 0, 0, 0, time.Local)
	read := func(text string) string {
		if err := os.WriteFile(log, []byte(text), 0o600); err != nil {
			t.Fatal(err)
		}
		s := ""
		for _, v := range versionsInLog(home, now) {
			s += fmt.Sprintf("%s %s %s\n", v.Version, v.Commit, time.Unix(v.At, 0).Format("01-02 15:04"))
		}
		return s
	}
	line := func(v, when string) string {
		return "MacPanel " + v + " (commit 63f017b, dibangun 2026-" + when + ")\n"
	}
	const other = "panel mendengarkan di 127.0.0.1:9100\n2026/12/29 10:06:00 http: something\n"
	if got := versionsInLog(filepath.Join(home, "none"), now); got != nil {
		t.Errorf("no log: %v", got)
	}
	if got := read(line("v1.6.2", "12-28 09:00") + other + line("v1.6.2", "12-28 09:00") + line("v1.6.2", "12-28 09:30") + other + "MacPanel v1.6.3 (commit 63f017b, built 2026-12-29 10:05)\n" + line("v1.6.3-2-gabc1234-dirty", "12-29 11:00") + line("v1.6.2", "12-29 11:30")); got !=
		"v1.6.2 63f017b 12-28 09:00\nv1.6.3 63f017b 12-29 10:05\nv1.6.3-2-gabc1234-dirty 63f017b 12-29 11:00\nv1.6.2 63f017b 12-29 11:30\n" {
		t.Errorf("both languages, starts of the same version: %q", got)
	}
	bad := "x" + line("v9.0.0", "12-28 10:00") + " " + line("v9.0.1", "12-28 10:00") + strings.TrimSuffix(line("v9.0.2", "12-28 10:00"), "\n") + "x\n" + line("<b>", "12-28 10:00") + line("v9", "12-28 10:00") + line("v9.0.3", "13-28 10:00") +
		line("v9.0.4", "12-29 12:01") + "MacPanel v9.0.5 (commit 63f017b, dibangun 2019-01-01 00:00)\n" + "MacPanel dev (dibangun 2026-12-28 10:00)\n" + "\x00\xff\n" + strings.Repeat("x", 5000) + line("v9.0.6", "12-28 10:00")
	if got := read(line("v1.0.0", "12-28 09:00") + bad + line("v0.9.0", "12-28 08:00") + line("v1.1.0", "12-28 11:00")); got != "v1.0.0 63f017b 12-28 09:00\nv1.1.0 63f017b 12-28 11:00\n" {
		t.Errorf("a damaged log: %q", got)
	}
	start := time.Now()
	huge := line("v1.0.0", "12-28 09:00") + strings.Repeat("y", 8<<20) + "\n" + line("v1.1.0", "12-28 11:00")
	if got := read(huge); got != "v1.1.0 63f017b 12-28 11:00\n" {
		t.Errorf("a huge log, of which only the end is read: %q", got)
	}
	var b strings.Builder
	for i := range 40_000 {
		b.WriteString(line(fmt.Sprintf("v1.%d.%d", i/1000, i%1000), "12-28 11:00"))
	}
	if n := strings.Count(read(b.String()), "\n"); n != logRows {
		t.Errorf("%d rows", n)
	}
	if d := time.Since(start); d > 5*time.Second {
		t.Errorf("took %s", d)
	}
}
