package traffic_test

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"

	"github.com/RafinityDigital/macpanel/internal/traffic"
)

type rule struct {
	id    int
	kind  string
	score int
	field []string
}

func found(verdict, page string, at int64, score int, rules ...rule) string {
	r := []string{}
	for _, x := range rules {
		f, _ := json.Marshal(x.field)
		r = append(r, fmt.Sprintf(`{"id":%d,"k":%q,"f":%s,"s":%d}`, x.id, x.kind, f, x.score))
	}
	return fmt.Sprintf(`{"t":%d,"h":"toko","u":%q,"v":%q,"n":%d,"r":[%s]}`, at, page, verdict, score, strings.Join(r, ","))
}

func lines(g []traffic.BodyGroup) string {
	out := []string{}
	for _, x := range g {
		out = append(out, fmt.Sprintf("%s %s %s [%s] %v n=%d last=%d %s", x.Result, x.Page, x.Field, x.Kind, x.Rules, x.N, x.Last, x.Allow))
	}
	return strings.Join(out, "\n")
}

func TestWhatWasFoundIsOneRowPerFormAndField(t *testing.T) {
	rows := []string{
		found("would", "/tulisan/12/simpan", 10, 10, rule{941100, "xss", 5, []string{"isi"}}, rule{941160, "xss", 5, []string{"isi"}}),
		found("would", "/tulisan/99/simpan", 30, 5, rule{941100, "xss", 5, []string{"isi", "judul"}}),
		found("log", "/kontak", 40, 3, rule{932235, "rce", 3, []string{"pesan"}}),
		found("block", "/masuk", 5, 5, rule{942100, "sqli", 5, []string{"email"}}),
		found("would", "/xmlrpc.php", 6, 5, rule{920420, "protocol", 5, nil}),
		found("would", "/pesan/***", 7, 5, rule{1, "jenis-baru", 5, []string{"a b"}}),
		`{"t":1,"h":"toko","u":"/a","v":"skip","why":"big"}`, `{"t":1,"h":"toko","u":"/a","v":"skip","why":"encoded"}`, `{"t":1,"h":"toko","u":"/a","v":"skip","why":"baru"}`,
	}
	groups, skipped, more := traffic.GroupBody(rows, `[]`)
	want := strings.Join([]string{
		"block /masuk email [sqli] [942100] n=1 last=5 /masuk",
		"would /tulisan/*/simpan isi [xss] [941100 941160] n=2 last=30 /tulisan/*",
		"would /tulisan/*/simpan judul [xss] [941100] n=1 last=30 /tulisan/*",
		"would /pesan/* ? [other] [1] n=1 last=7 /pesan/*",
		"would /xmlrpc.php  [protocol] [920420] n=1 last=6 /xmlrpc.php",
		"low /kontak pesan [rce] [932235] n=1 last=40 /kontak",
	}, "\n")
	if got := lines(groups); got != want || more {
		t.Errorf("%v\n%s\nwant\n%s", more, got, want)
	}
	if skipped != "1 0 0 1" {
		t.Errorf("skipped: %s", skipped)
	}
	many := []string{}
	for i := range 120 {
		many = append(many, found("log", fmt.Sprintf("/h%d", i), 1, 3, rule{1, "xss", 3, []string{"a"}}))
	}
	if g, _, more := traffic.GroupBody(many, `[]`); len(g) != 100 || !more {
		t.Errorf("%d rows, more %v", len(g), more)
	}
}

// What the owner allowed is no reason any more to wait with Block, also for what was found before that.
func TestWhatIsAllowedNoLongerCounts(t *testing.T) {
	both := found("would", "/tulisan/12/simpan", 10, 8, rule{941100, "xss", 5, []string{"isi"}}, rule{920300, "protocol", 3, nil})
	for allow, want := range map[string]string{
		`[]`: "would /tulisan/*/simpan  [protocol] [920300] n=1 last=10 /tulisan/*\nwould /tulisan/*/simpan isi [xss] [941100] n=1 last=10 /tulisan/*",
		`[{"rule":941100,"page":"/tulisan/*","field":"isi"}]`:         "low /tulisan/*/simpan  [protocol] [920300] n=1 last=10 /tulisan/*",
		`[{"rule":941100,"page":"/tulisan/12/simpan","field":"isi"}]`: "low /tulisan/*/simpan  [protocol] [920300] n=1 last=10 /tulisan/*",
		`[{"rule":941100,"page":"/tulisan/*","field":""}]`:            "low /tulisan/*/simpan  [protocol] [920300] n=1 last=10 /tulisan/*",
		`[{"rule":920300,"page":"/tulisan/*","field":""}]`:            "would /tulisan/*/simpan isi [xss] [941100] n=1 last=10 /tulisan/*",
		`[{"rule":0,"page":"/tulisan/*","field":""}]`:                 "",
		`[{"rule":941100,"page":"/tulisan/13/simpan","field":"isi"}]`: "would /tulisan/*/simpan  [protocol] [920300] n=1 last=10 /tulisan/*\nwould /tulisan/*/simpan isi [xss] [941100] n=1 last=10 /tulisan/*",
		`[{"rule":941100,"page":"/tulisan/*","field":"judul"}]`:       "would /tulisan/*/simpan  [protocol] [920300] n=1 last=10 /tulisan/*\nwould /tulisan/*/simpan isi [xss] [941100] n=1 last=10 /tulisan/*",
		`[{"rule":941101,"page":"/tulisan/*","field":"isi"}]`:         "would /tulisan/*/simpan  [protocol] [920300] n=1 last=10 /tulisan/*\nwould /tulisan/*/simpan isi [xss] [941100] n=1 last=10 /tulisan/*",
	} {
		if g, _, _ := traffic.GroupBody([]string{both}, allow); lines(g) != want {
			t.Errorf("%s:\n%s\nwant\n%s", allow, lines(g), want)
		}
	}
	// The same rule met two fields and only one is allowed: the request would still be refused.
	two := found("would", "/a", 1, 10, rule{941100, "xss", 5, []string{"isi", "judul"}})
	if g, _, _ := traffic.GroupBody([]string{two}, `[{"rule":941100,"page":"/a","field":"isi"}]`); lines(g) != "would /a judul [xss] [941100] n=1 last=1 /a" {
		t.Error(lines(g))
	}
}

// An import sends the same field once for every row. That is one row in the list, and one thing to allow.
func TestEveryRowOfAnImportIsOneField(t *testing.T) {
	rows := []string{
		found("would", "/impor", 1, 5, rule{941100, "xss", 5, []string{"json.baris.0.catatan", "json.baris.1.catatan"}}),
		found("would", "/impor", 2, 5, rule{941100, "xss", 5, []string{"json.baris.17.catatan"}}),
	}
	if g, _, _ := traffic.GroupBody(rows, `[]`); lines(g) != "would /impor json.baris.*.catatan [xss] [941100] n=2 last=2 /impor" {
		t.Error(lines(g))
	}
	if g, _, _ := traffic.GroupBody(rows, `[{"rule":941100,"page":"/impor","field":"json.baris.*.catatan"}]`); len(g) != 0 {
		t.Error(lines(g))
	}
	if g, _, _ := traffic.GroupBody(rows, `[{"rule":941100,"page":"/impor","field":"json.baris.*.nama"}]`); len(g) != 1 {
		t.Error(lines(g))
	}
}

func TestAPageIsShownWithoutWhatIsPrivate(t *testing.T) {
	for in, want := range map[string][2]string{
		"/":                                    {"/", "/"},
		"/a?token=RAHASIA":                     {"/a", "/a"},
		"/reset/***":                           {"/reset/*", "/reset/*"},
		"/reset/***/kirim":                     {"/reset/*/kirim", "/reset/*"},
		"/12":                                  {"/*", "/*"},
		"/a/1/2/b":                             {"/a/*/*/b", "/a/*"},
		"/spasi di sini":                       {"/spasi di sini", ""},
		strings.Repeat("/ab", 100):             {strings.Repeat("/ab", 66) + "/*", strings.Repeat("/ab", 66) + "/*"},
		"/reset/" + strings.Repeat("a1B2", 16): {"/reset/*", "/reset/*"},
	} {
		if page, allow := traffic.BodyPage(in); page != want[0] || allow != want[1] {
			t.Errorf("%s: %q %q", in, page, allow)
		}
	}
	for page, ok := range map[string]bool{"/": true, "/*": true, "/a/*": true, "/*/a": false, "/a*b*": false, "a": false, "": false, "/a?b": false, "/a#b": false, "/a\n": false, "/a\"b": false, "/a`b": false, "/" + strings.Repeat("a", 200): false} {
		if traffic.BodyPageOK(page) != ok {
			t.Errorf("%q: %v", page, !ok)
		}
	}
}
