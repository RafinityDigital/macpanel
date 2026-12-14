package core

import (
	"regexp"
	"sort"
	"strings"
	"sync"
)

// ErrText memetakan satu pesan galat yang bisa sampai ke klien ke kode stabil. Kode = kunci terjemahan UI
// (ui/src/i18n/locales/parts/err.<bahasa>.ts). Msg adalah teks Indonesia apa adanya; bagian yang berubah
// ditulis {nama} dan dikirim sebagai args. Pesan yang dibuat dari err.Error() keluaran lab/OS tetap tampil apa adanya.
type ErrText struct {
	Code string
	Msg  string
}

var phRE = regexp.MustCompile(`\{(\w+)\}`)

type errPattern struct {
	code  string
	re    *regexp.Regexp
	names []string
	fixed int // panjang bagian tetap: pola paling spesifik dicoba lebih dulu
}

var (
	errOnce  sync.Once
	errExact map[string]string
	errPats  []errPattern
)

func errIndex() {
	errExact = map[string]string{}
	for _, e := range ErrTexts {
		locs := phRE.FindAllStringSubmatchIndex(e.Msg, -1)
		if len(locs) == 0 {
			errExact[e.Msg] = e.Code
			continue
		}
		var b strings.Builder
		b.WriteString(`^`)
		var names []string
		prev, fixed := 0, 0
		for _, l := range locs {
			b.WriteString(regexp.QuoteMeta(e.Msg[prev:l[0]]))
			fixed += l[0] - prev
			b.WriteString(`([\s\S]*?)`)
			names = append(names, e.Msg[l[2]:l[3]])
			prev = l[1]
		}
		b.WriteString(regexp.QuoteMeta(e.Msg[prev:]))
		fixed += len(e.Msg) - prev
		b.WriteString(`$`)
		errPats = append(errPats, errPattern{e.Code, regexp.MustCompile(b.String()), names, fixed})
	}
	sort.SliceStable(errPats, func(i, j int) bool { return errPats[i].fixed > errPats[j].fixed })
}

// ErrCode mencari kode untuk sebuah pesan galat: cocok persis dulu, lalu pola ber-placeholder. Kode kosong = belum terdaftar.
func ErrCode(msg string) (string, map[string]string) {
	errOnce.Do(errIndex)
	if c, ok := errExact[msg]; ok {
		return c, nil
	}
	for _, p := range errPats {
		m := p.re.FindStringSubmatch(msg)
		if m == nil {
			continue
		}
		args := make(map[string]string, len(p.names))
		for i, n := range p.names {
			args[n] = m[i+1]
		}
		return p.code, args
	}
	return "", nil
}

// ErrBody menyusun badan JSON galat: "error" tetap teks asli (cadangan untuk klien lama dan bahasa tanpa terjemahan),
// ditambah "code" dan "args" bila pesannya terdaftar.
func ErrBody(msg string) map[string]any {
	body := map[string]any{"error": msg}
	if c, args := ErrCode(msg); c != "" {
		body["code"] = c
		if len(args) > 0 {
			body["args"] = args
		}
	}
	return body
}
