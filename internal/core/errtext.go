package core

import (
	"regexp"
	"sort"
	"strings"
	"sync"
)

// ErrText maps one error message that can reach the client to a stable code. Code = the UI translation key (ui/src/i18n/locales/parts/err.<language>.ts). Msg
// is the Indonesian text itself; the parts that change are written as {name} and sent as args. Messages built from the err.Error() of lab/OS output are still
// shown as they are.
type ErrText struct {
	Code string
	Msg  string
}

var phRE = regexp.MustCompile(`\{(\w+)\}`)

type errPattern struct {
	code  string
	re    *regexp.Regexp
	names []string
	fixed int // length of the fixed part: the most specific pattern is tried first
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

// ErrCode looks up the code for an error message: first an exact match, then the patterns with placeholders. An empty code = not registered yet.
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

// ErrBody builds the JSON body of an error: "error" stays the original text (a fallback for old clients and languages without a translation), plus "code" and
// "args" when the message is registered.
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
