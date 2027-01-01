// Package traffic turns the request log of the sites into statistics and into the list of what the WAF saw. The log is written by nginx in the format that
// `macpanel waf` sets up (cli/labcli/waf.py), one JSON object per line, for every site.
package traffic

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net"
	"os"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode/utf8"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

const (
	posKey    = "traffic_pos"
	every     = 10 * time.Second // a block has to follow soon after the attack
	chunk     = 4 << 20
	maxBehind = 64 << 20            // after a long time off, older lines are skipped
	maxAge    = 31 * 24 * time.Hour // older lines are not counted
	maxPath   = 120
)

type line struct {
	T    float64 `json:"t"`
	Host string  `json:"h"`
	IP   string  `json:"ip"`
	M    string  `json:"m"`
	U    string  `json:"u"`
	S    int     `json:"s"`
	B    int64   `json:"b"`
	D    float64 `json:"d"`
	A    string  `json:"a"`
	R    string  `json:"r"`
	V    string  `json:"v"`
	L    string  `json:"l"`
	F    string  `json:"f"` // the site that the visitor came from
	C    string  `json:"c"` // the country, when Cloudflare named it
	P    int     `json:"p"` // 1 = a page was sent
	I    string  `json:"i"` // the number that an error page shows
	Q    int     `json:"q"` // 1 = a login that failed
}

// held: the page for a site under attack held this request back. nginx writes down one of checkSample.
func (l *line) held() bool { return l.V == "check" }

// stopped: what the WAF refused, and by which rule. The owner's own lists are their own rule, and so are the automatic blocking and the lists of known bad
// addresses.
func (l *line) stopped() bool {
	switch {
	case l.held():
		l.R = l.V
	case l.L == "REJECTED":
		l.R, l.V = "rate", "limit"
	case l.V == "ip", l.V == "ua", l.V == "path", l.V == "country", l.V == "auto", l.V == "list":
		l.R = l.V
	default:
		return l.V == "block"
	}
	return true
}

// view: a page that a person looked at. A page that did not change since the last visit is sent without a type.
func (l *line) view() bool {
	u, _, _ := strings.Cut(l.U, "?")
	return l.M == "GET" && (l.S == 200 && l.P == 1 || l.S == 304 && (strings.HasSuffix(u, "/") || strings.HasSuffix(u, ".html")))
}

func LogFile(a *core.App) string { return a.SitesLog() }

var (
	ruleRE = regexp.MustCompile(`^[a-z]{1,16}$`)
	fromRE = regexp.MustCompile(`^[a-z0-9.-]{1,100}$`)
	ccRE   = regexp.MustCompile(`^(?:[A-Z]{2}|T1)$`)
	idRE   = regexp.MustCompile(`/(?:[0-9]+|[0-9a-fA-F]{8}-[0-9a-fA-F-]{27}|[0-9a-fA-F]{24,64})(/|$)`)
)

// page: the address without what differs per visit: the query, and numbers or ids that are a whole part of the path.
func page(u string) string {
	u, _, _ = strings.Cut(u, "?")
	for range 2 { // neighbors share a slash
		u = idRE.ReplaceAllString(u, "/*$1")
	}
	return clip(u, maxPath)
}

func clip(s string, n int) string {
	s = store.Clean(strings.ToValidUTF8(s, "?"), 4*n)
	for len(s) > n {
		_, size := utf8.DecodeLastRuneInString(s)
		s = s[:len(s)-size]
	}
	return s
}

func dayOf(t time.Time) int64 {
	return time.Date(t.Year(), t.Month(), t.Day(), 0, 0, 0, 0, t.Location()).Unix()
}

// add counts one line. What nginx refused is not a visit: it counts as a hit only.
func add(b *store.TrafficBatch, c *counter, raw []byte, now time.Time, gone map[string]int64) {
	var l line
	if json.Unmarshal(raw, &l) != nil {
		return
	}
	site, _, _ := strings.Cut(l.Host, ".")
	sec := int64(l.T)
	if !core.SiteRE.MatchString(site) || sec > now.Unix()+3600 || sec < now.Add(-maxAge).Unix() || sec <= gone[site] {
		return
	}
	at := time.Unix(sec, 0).In(now.Location())
	hour, day := store.SiteTime{Site: site, T: sec - sec%3600}, store.SiteTime{Site: site, T: dayOf(at)}
	ip := net.ParseIP(l.IP)
	if ip == nil {
		return
	}
	if l.held() { // no visit, and no sign of an attack: everybody gets that page once
		b.Held[store.SiteTime{Site: site, T: sec - sec%60}] += checkSample
		return
	}
	l.IP = ip.String()
	if !ccRE.MatchString(l.C) {
		l.C = ""
	}
	dim := func(kind, name string) {
		if name != "" {
			b.Dims[store.DimKey{SiteTime: day, Kind: kind, Name: name}]++
		}
	}
	c.see(&l, site, now.Unix())
	stopped := l.stopped()
	if l.V != "" && ruleRE.MatchString(l.R) && ruleRE.MatchString(l.V) {
		k := store.HitKey{SiteTime: hour, IP: l.IP, Rule: l.R, Verdict: l.V}
		h := b.Hits[k]
		if h == nil {
			h = &store.Hit{}
			b.Hits[k] = h
		}
		h.N++
		h.Last, h.Path, h.UA, h.CC = sec, clip(l.M+" "+core.CleanLog(l.U), 300), clip(l.A, 160), l.C
		dim(store.DimAttack, page(l.U))
	}
	if stopped {
		return
	}
	ms := int64(l.D * 1000)
	v := b.Hours[hour]
	if v == nil {
		v = &store.Visits{}
		b.Hours[hour] = v
	}
	p := b.Pages[store.SiteName{SiteTime: day, Name: page(l.U)}]
	if p == nil {
		p = &store.PageHits{}
		b.Pages[store.SiteName{SiteTime: day, Name: page(l.U)}] = p
	}
	who := parseAgent(l.A)
	if who.Bot != "" {
		dim("who", "bot")
		dim("bot", who.Bot)
	} else {
		dim("who", "human")
	}
	dim("status", strconv.Itoa(l.S))
	if l.view() {
		v.Views++
		p.Views++
		dim("browser", who.Browser)
		dim("system", who.System)
		dim("device", who.Device)
		dim("country", l.C)
		if from := strings.TrimPrefix(strings.ToLower(l.F), "www."); fromRE.MatchString(from) {
			dim("from", from)
		}
	}
	v.Req++
	v.Bytes += l.B
	v.MS += ms
	p.N++
	p.MS += ms
	p.Max = max(p.Max, ms)
	switch l.S / 100 {
	case 4:
		v.E4++
	case 5:
		v.E5++
		p.E5++
	}
	b.IPs[store.SiteName{SiteTime: day, Name: l.IP}]++
}

func newBatch() store.TrafficBatch {
	return store.TrafficBatch{Hours: map[store.SiteTime]*store.Visits{}, IPs: map[store.SiteName]int64{}, Pages: map[store.SiteName]*store.PageHits{}, Hits: map[store.HitKey]*store.Hit{}, Dims: map[store.DimKey]int64{}, Held: map[store.SiteTime]int64{}}
}

// Collect reads what was added to the log since the last time. A log that became smaller was rotated and is read from its start.
func Collect(a *core.App) error {
	reading.Lock()
	defer reading.Unlock()
	return collect(a)
}

// reading: two requests at the same moment must not count the same lines twice, and nobody counts while the file is rewritten.
var reading sync.Mutex

func collect(a *core.App) error {
	f, err := os.Open(LogFile(a))
	if err != nil {
		return err
	}
	defer f.Close()
	fi, err := f.Stat()
	if err != nil {
		return err
	}
	pos, _ := strconv.ParseInt(a.Store.Setting(posKey, "0"), 10, 64)
	if pos < 0 || pos > fi.Size() {
		pos = 0
	}
	pos = max(pos, fi.Size()-maxBehind)
	buf, gone, count := make([]byte, chunk), a.Store.TrafficGone(), guardOf(a).count
	for {
		n, err := f.ReadAt(buf, pos)
		if err != nil && err != io.EOF {
			return err
		}
		end := bytes.LastIndexByte(buf[:n], '\n') + 1
		if end == 0 {
			if n < chunk {
				return nil // nothing, or a line that is still being written
			}
			end = n // a line longer than the buffer: nginx does not write those
		}
		b, now := newBatch(), a.Now()
		for l := range bytes.SplitSeq(buf[:end], []byte{'\n'}) {
			if len(l) > 0 {
				add(&b, count, l, now, gone)
			}
		}
		pos += int64(end)
		if err := a.Store.AddTraffic(b, posKey, strconv.FormatInt(pos, 10)); err != nil {
			return err
		}
	}
}

func Run(ctx context.Context, a *core.App) {
	go runBody(ctx, a) // a loop of its own: it waits for a process, and a block has to follow soon after the attack
	go runLists(ctx, a)
	tk := time.NewTicker(every)
	defer tk.Stop()
	var pruned time.Time
	for {
		_ = Collect(a)                                                        // no log yet: `macpanel waf install` was not run, and the page says so
		if now := a.Now(); now.Sub(pruned) > 6*time.Hour && now.Hour() != 3 { // at three the logs are rotated
			Tidy(a)
			pruned = now
		}
		guard(a)
		select {
		case <-ctx.Done():
			return
		case <-tk.C:
		}
	}
}
