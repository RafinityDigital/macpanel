package inspect

import (
	"crypto/hmac"
	"crypto/md5"
	"crypto/sha256"
	"encoding/base64"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"net/netip"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
)

// The check page of a site that is under attack (`macpanel public attack`). nginx shows it to every browser without a pass, and hands what its script asks to pass.sock:
// a question costs a browser a moment of computing, and the right answer is worth a pass. nginx checks the pass by itself (secure_link), so this process only hears from
// those who have none yet.
//
// Nothing is remembered about a visitor: the question is signed, with his address and the time in it. It can be answered twice, for two tabs.
const (
	passSock = "pass.sock"
	passBits = 13          // zeros that the SHA-256 of an answer begins with. With 16 some browsers needed three seconds
	passAge  = 120         // seconds in which a question can be answered
	passLife = 6 * 60 * 60 // seconds that a pass is good for
	maxReply = 512         // bytes of an answer
	inside   = 256         // connections at once, so that a flood costs no more memory than these. nginx says no to the others, and the script tries again
	signed   = 32          // characters of a signature
)

// gate is a check page that is switched on.
type gate struct {
	checkPage
	site string
	*passes
}

// passes are counted since it was switched on, in memory only.
type passes struct{ asked, passed atomic.Int64 }

// gatesOf keeps the counts of a check page that is still the same one.
func gatesOf(pages map[string]checkPage, was map[string]*gate) map[string]*gate {
	out := make(map[string]*gate, len(pages))
	for name, p := range pages {
		g := &gate{p, name, &passes{}}
		if old := was[name]; old != nil && old.Since == p.Since {
			g.passes = old.passes
		}
		out[name] = g
	}
	return out
}

// question is the text for a visitor at a time. The same words always give the same text, so an answer is checked by asking again.
func (g *gate) question(at int64, ip string) string {
	t := strconv.FormatInt(at, 10)
	m := hmac.New(sha256.New, []byte(g.Key))
	_, _ = io.WriteString(m, "ask|"+t+"|"+ip+"|"+g.site)
	return t + "." + hex.EncodeToString(m.Sum(nil))[:signed]
}

// pass is what nginx works out as well: secure_link_md5 "$secure_link_expires|$mp_client|<site>|<key>". It knows nothing but MD5, which does here because the key is at the
// end and long.
func (g *gate) pass(until int64, ip string) string {
	t := strconv.FormatInt(until, 10)
	sum := md5.Sum([]byte(t + "|" + ip + "|" + g.site + "|" + g.Key))
	return base64.RawURLEncoding.EncodeToString(sum[:]) + "," + t
}

// right: whether this is an answer to a question that this visitor got a moment ago.
func (g *gate) right(raw []byte, now int64, ip string) bool {
	var a struct {
		C string      `json:"c"`
		N json.Number `json:"n"`
	}
	if json.Unmarshal(raw, &a) != nil {
		return false
	}
	t, _, _ := strings.Cut(a.C, ".")
	at, err := strconv.ParseInt(t, 10, 64)
	if err != nil || at > now || now-at > passAge || !hmac.Equal([]byte(a.C), []byte(g.question(at, ip))) {
		return false
	}
	sum := sha256.Sum256([]byte(a.C + ":" + a.N.String()))
	return binary.BigEndian.Uint32(sum[:])>>(32-passBits) == 0
}

// signedIP is the address in the header, to the letter: nginx signs what it has itself, and Go would write some addresses in another way.
func signedIP(r *http.Request) (string, bool) {
	ip := r.Header.Get("X-Mp-Ip")
	a, err := netip.ParseAddr(ip)
	return ip, err == nil && a.Zone() == "" // a zone can hold any text
}

// pass answers the script of a check page: GET is for a question, POST brings the answer. It waits for nothing that the forms use.
func (s *service) pass(w http.ResponseWriter, r *http.Request) {
	defer func() { _, _ = io.Copy(io.Discard, r.Body) }() // as in answer
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	refuse := func(code int) {
		w.WriteHeader(code)
		_, _ = io.WriteString(w, "{}")
	}
	g := s.rules.Load().gates[r.Header.Get("X-Mp-Site")]
	if g == nil {
		refuse(http.StatusNotFound)
		return
	}
	ip, ok := signedIP(r)
	if !ok {
		refuse(http.StatusForbidden)
		return
	}
	now := s.now().Unix()
	switch r.Method {
	case http.MethodGet:
		g.asked.Add(1)
		_ = json.NewEncoder(w).Encode(struct {
			C string `json:"c"`
			B int    `json:"b"`
		}{g.question(now, ip), passBits})
	case http.MethodPost:
		raw, err := io.ReadAll(io.LimitReader(r.Body, maxReply+1))
		if err != nil || len(raw) > maxReply || !g.right(raw, now, ip) {
			refuse(http.StatusForbidden)
			return
		}
		g.passed.Add(1)
		// Written by hand: net/http puts a value with a comma in quotes, and nginx would take them for a part of it.
		tail := "; Path=/; SameSite=Lax; Max-Age=" + strconv.Itoa(passLife)
		safe := ""
		if r.Header.Get("X-Mp-Https") == "1" {
			safe = "; Secure"
		}
		w.Header().Add("Set-Cookie", "mp_pass="+g.pass(now+passLife, ip)+tail+"; HttpOnly"+safe)
		w.Header().Add("Set-Cookie", "mp_seen=1"+tail+safe) // the script looks for this one, to see whether the browser keeps cookies
		_, _ = io.WriteString(w, "{}")
	default:
		w.Header().Set("Allow", "GET, POST")
		refuse(http.StatusMethodNotAllowed)
	}
}

// crowd is a listener that lets in as many connections as there are places. The others wait at the socket, where they take no memory of this process.
type crowd struct {
	net.Listener
	places chan struct{}
}

func (l crowd) Accept() (net.Conn, error) {
	l.places <- struct{}{}
	c, err := l.Listener.Accept()
	if err != nil {
		<-l.places
		return nil, err
	}
	return guest{c, sync.OnceFunc(func() { <-l.places })}, nil
}

type guest struct {
	net.Conn
	leave func()
}

func (c guest) Close() error {
	defer c.leave()
	return c.Conn.Close()
}
