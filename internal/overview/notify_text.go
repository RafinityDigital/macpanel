package overview

import (
	"fmt"
	"regexp"
	"strconv"
	"strings"
	"sync"
)

// The sentences of the phone messages. Their table (notify_text_gen.go) is made by `make gen-api` from the UI dictionary, so a message on the phone is the same
// as in the panel and no sentence is written twice.

// defaultLang: the message language of an installation that has not chosen one; the same as before the choice existed.
const defaultLang = "id"

var phRE = regexp.MustCompile(`\{(\w+)\}`)

// pushText: the sentence for a key with its {parts} filled in. False when the key does not exist or a part has no value.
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

// mustText: the sentence of a push.* key whose arguments are always complete.
func mustText(lang, key string, args map[string]any) string {
	s, _ := pushText(lang, key, args)
	return s
}

// argText: a number from the stored state (JSON) arrives as float64.
func argText(v any) string {
	if f, ok := v.(float64); ok {
		return strconv.FormatFloat(f, 'f', -1, 64)
	}
	return fmt.Sprint(v)
}

// alertText: the title and body of an alert in the message language. What is not in the dictionary yet uses the text of the server.
func alertText(lang, code string, args map[string]any, title, detail string) (string, string) {
	t, ok1 := pushText(lang, "alert."+code+".t", args)
	d, ok2 := pushText(lang, "alert."+code+".d", args)
	if !ok1 || !ok2 {
		return title, detail
	}
	return t, d
}

// HasLang: messages can be written in this language.
func HasLang(lang string) bool { return pushTexts[lang] != nil }

// Say writes an alert the way the phone messages do. recovered is the title of the message for when it is over.
func Say(lang string, al Alert) (title, detail, recovered string) {
	title, detail = alertText(lang, al.Code, al.Args, al.Title, al.Detail)
	return title, detail, mustText(lang, "push.recovered.t", map[string]any{"title": title})
}

// SayRecovered: the body of that message.
func SayRecovered(lang string) string { return mustText(lang, "push.recovered.d", nil) }

type reason struct {
	key   string
	re    *regexp.Regexp
	names []string
}

// reasons: the reasons that arrive as text (backup.sh, lab), recognized by their sentence in the base language.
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

// reasonText translates a reason it knows; the output of other tools stays as it is.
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
