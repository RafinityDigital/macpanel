package inspect

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/netip"
	"net/url"
	"os"
	"path"
	"regexp"
	"slices"
	"strings"
	"sync"
	"unicode/utf8"
)

// What happened to a request, and why its body was not looked at.
const (
	logged  = "log"   // a rule matched, below the score that is refused
	would   = "would" // it would have been refused if the site blocked
	blocked = "block"
	skipped = "skip"

	tooBig  = "big"
	fields  = "fields"
	busy    = "busy"
	encoded = "encoded"
)

// record is one line of the log. It holds nothing that was sent: no values, no query, no messages of the engine, which quote what they matched.
type record struct {
	T       int64  `json:"t"`
	Site    string `json:"h"`
	ID      string `json:"i"`
	IP      string `json:"ip"`
	Method  string `json:"m"`
	Page    string `json:"u"`
	Verdict string `json:"v"`
	Score   int    `json:"n"`
	Why     string `json:"why"`
	Rules   []hit  `json:"r"`
}

// journal is the file with one JSON line per request. It is opened for appending, because logrotate.sh empties it while it is in use.
type journal struct {
	mu     sync.Mutex
	f      *os.File
	failed bool
}

func openJournal(path string) (*journal, error) {
	f, err := os.OpenFile(path, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o600)
	if err != nil {
		return nil, err
	}
	// One that was there already may be open to others. macpanel makes it private, and its box does not let this process change the mode of a file.
	if st, err := f.Stat(); err != nil || st.Mode().Perm()&0o077 != 0 && f.Chmod(0o600) != nil {
		_ = f.Close()
		return nil, fmt.Errorf("%s can be read by other accounts of this Mac", path)
	}
	return &journal{f: f}, nil
}

func (j *journal) write(r record) {
	if r.Rules == nil {
		r.Rules = []hit{}
	}
	b, err := json.Marshal(r)
	if err != nil {
		return
	}
	j.mu.Lock()
	defer j.mu.Unlock()
	_, err = j.f.Write(append(b, '\n'))
	j.failed = err != nil
}

func (j *journal) broken() bool {
	j.mu.Lock()
	defer j.mu.Unlock()
	return j.failed
}

var (
	idRE    = regexp.MustCompile(`^[A-Za-z0-9-]{1,64}$`)
	methods = []string{"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
	// longRE is a run of characters as keys have them. Words in an address are shorter, and are separated by - or _.
	longRE = regexp.MustCompile(`[A-Za-z0-9+=~]{16,}`)
	// keyPageRE: pages whose next part is a key, the same words as in the log of nginx (waf.py).
	keyPageRE = regexp.MustCompile(`(?i)reset|verif|confirm|activat|invit|magic|token`)
)

// visitor is the address in the header, or "" when it is none.
func visitor(r *http.Request) string {
	a, err := netip.ParseAddr(r.Header.Get("X-Mp-Ip"))
	if err != nil {
		return ""
	}
	return a.WithZone("").Unmap().String()
}

func requestID(r *http.Request) string {
	if id := r.Header.Get("X-Mp-Id"); idRE.MatchString(id) {
		return id
	}
	return ""
}

func method(r *http.Request) string {
	if slices.Contains(methods, r.Method) {
		return r.Method
	}
	return "?" // a visitor can write anything there
}

// page is the address as nginx sees it when it chooses what to do: decoded, without // and /../, and without the query. Exceptions are compared with it, so
// /hook/../login is /login.
func page(r *http.Request) string {
	raw, _, _ := strings.Cut(r.RequestURI, "?")
	if u, err := url.ParseRequestURI(raw); err == nil {
		raw = u.Path
	}
	p := path.Clean("/" + raw)
	if strings.HasSuffix(raw, "/") && p != "/" {
		p += "/"
	}
	return p
}

// shown is a page as it is logged. A part that is a key becomes ***.
func shown(p string) string {
	parts := strings.Split(p, "/")
	after := false // behind /reset-password/ and the like, every longer part with a digit is one
	for i, s := range parts {
		if isKey(s) || (after && len(s) >= 16 && hasDigit(s)) {
			parts[i] = "***"
		}
		after = after || keyPageRE.MatchString(s)
	}
	p = strings.Join(parts, "/")
	if len(p) > 200 {
		p = p[:200]
		for !utf8.ValidString(p) && len(p) > 196 { // half a character at the end
			p = p[:len(p)-1]
		}
	}
	return p
}

func hasDigit(s string) bool { return strings.ContainsAny(s, "0123456789") }

// isKey: whether a text looks like a token and not like words.
func isKey(s string) bool { return slices.ContainsFunc(longRE.FindAllString(s, -1), hasDigit) }
