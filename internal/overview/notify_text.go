package overview

import (
	"fmt"
	"regexp"
	"strconv"
	"strings"
	"sync"
)

// Kalimat pesan ke ponsel. Tabelnya (notify_text_gen.go) dibuat `make gen-api` dari kamus UI, jadi pesan di ponsel sama dengan yang tampil di
// panel dan tidak ada kalimat yang ditulis dua kali.

// defaultLang: bahasa pesan pemasangan yang belum memilih; sama dengan sebelum pilihannya ada.
const defaultLang = "id"

var phRE = regexp.MustCompile(`\{(\w+)\}`)

// pushText: kalimat sebuah kunci dengan {bagian}-nya terisi. False bila kuncinya tidak ada atau ada bagian yang tidak punya isi.
func pushText(lang, key string, args map[string]any) (string, bool) {
	words := pushTexts[lang]
	msg, ok := words[key]
	if one, has := words[key+".one"]; has && argText(args["n"]) == "1" {
		msg = one
	}
	out := phRE.ReplaceAllStringFunc(msg, func(m string) string {
		name := m[1 : len(m)-1]
		v, has := args[name]
		if !has {
			ok = false
			return m
		}
		if name == "err" {
			return reasonText(lang, argText(v))
		}
		return argText(v)
	})
	return out, ok
}

// mustText: kalimat kunci push.* yang argumennya selalu lengkap.
func mustText(lang, key string, args map[string]any) string {
	s, _ := pushText(lang, key, args)
	return s
}

// argText: angka dari keadaan yang tersimpan (JSON) datang sebagai float64.
func argText(v any) string {
	if f, ok := v.(float64); ok {
		return strconv.FormatFloat(f, 'f', -1, 64)
	}
	return fmt.Sprint(v)
}

// alertText: judul dan isi peringatan dalam bahasa pesan. Yang belum ada di kamus memakai teks server.
func alertText(lang, code string, args map[string]any, title, detail string) (string, string) {
	t, ok1 := pushText(lang, "alert."+code+".t", args)
	d, ok2 := pushText(lang, "alert."+code+".d", args)
	if !ok1 || !ok2 {
		return title, detail
	}
	return t, d
}

type reason struct {
	key   string
	re    *regexp.Regexp
	names []string
}

// reasons: alasan yang datang sebagai teks (backup.sh, lab), dikenali lewat kalimat bahasa dasarnya.
var reasons = sync.OnceValue(func() []reason {
	out := []reason{}
	for k, msg := range pushTexts[defaultLang] {
		if strings.HasPrefix(k, "alert.") || strings.HasPrefix(k, "push.") {
			continue
		}
		r := reason{key: k}
		src, prev := "^", 0
		for _, m := range phRE.FindAllStringSubmatchIndex(msg, -1) {
			src += regexp.QuoteMeta(msg[prev:m[0]]) + `([\s\S]*?)`
			r.names = append(r.names, msg[m[2]:m[3]])
			prev = m[1]
		}
		r.re = regexp.MustCompile(src + regexp.QuoteMeta(msg[prev:]) + "$")
		out = append(out, r)
	}
	return out
})

// reasonText menerjemahkan alasan yang dikenal; keluaran alat lain tetap apa adanya.
func reasonText(lang, raw string) string {
	for _, r := range reasons() {
		m := r.re.FindStringSubmatch(raw)
		if m == nil {
			continue
		}
		args := map[string]any{}
		for i, n := range r.names {
			args[n] = m[i+1]
		}
		if s, ok := pushText(lang, r.key, args); ok {
			return s
		}
	}
	return raw
}
