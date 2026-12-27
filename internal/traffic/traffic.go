// Package traffic turns the request log of the sites into statistics and into the list of what the WAF saw. The log is written by nginx in the format that
// `lab waf` sets up (cli/labcli/waf.py), one JSON object per line, for every site.
package traffic

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

const (
	posKey      = "traffic_pos"
	every       = 30 * time.Second
	chunk       = 4 << 20
	maxBehind   = 64 << 20 // after a long time off, older lines are skipped
	keepDetails = 30 * 24 * time.Hour
	keepNumbers = 400 * 24 * time.Hour
	maxPath     = 120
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
}

func LogFile(a *core.App) string { return filepath.Join(filepath.Dir(a.LogDir), "macpanel-sites.log") }

var (
	ruleRE = regexp.MustCompile(`^[a-z]{1,16}$`)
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
func add(b *store.TrafficBatch, raw []byte, now time.Time) {
	var l line
	if json.Unmarshal(raw, &l) != nil {
		return
	}
	site, _, _ := strings.Cut(l.Host, ".")
	sec := int64(l.T)
	if !core.SiteRE.MatchString(site) || sec > now.Unix()+3600 || sec < now.Add(-keepDetails).Unix() {
		return
	}
	at := time.Unix(sec, 0).In(now.Location())
	hour, day := store.SiteTime{Site: site, T: sec - sec%3600}, store.SiteTime{Site: site, T: dayOf(at)}
	ip := net.ParseIP(l.IP)
	if ip == nil {
		return
	}
	l.IP = ip.String()
	limited := l.L == "REJECTED"
	if limited {
		l.R, l.V = "rate", "limit"
	} else if l.V == "ip" {
		l.R = "ip"
	}
	if l.V != "" && ruleRE.MatchString(l.R) && ruleRE.MatchString(l.V) {
		k := store.HitKey{SiteTime: hour, IP: l.IP, Rule: l.R, Verdict: l.V}
		h := b.Hits[k]
		if h == nil {
			h = &store.Hit{}
			b.Hits[k] = h
		}
		h.N++
		h.Last, h.Path, h.UA = sec, clip(l.M+" "+core.CleanLog(l.U), 300), clip(l.A, 160)
	}
	if limited || l.V == "ip" || l.V == "block" {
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
	return store.TrafficBatch{Hours: map[store.SiteTime]*store.Visits{}, IPs: map[store.SiteName]int64{}, Pages: map[store.SiteName]*store.PageHits{}, Hits: map[store.HitKey]*store.Hit{}}
}

// Collect reads what was added to the log since the last time. A log that became smaller was rotated and is read from its start.
func Collect(a *core.App) error {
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
	buf := make([]byte, chunk)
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
				add(&b, l, now)
			}
		}
		pos += int64(end)
		if err := a.Store.AddTraffic(b, posKey, strconv.FormatInt(pos, 10)); err != nil {
			return err
		}
	}
}

func Run(ctx context.Context, a *core.App) {
	tk := time.NewTicker(every)
	defer tk.Stop()
	var pruned time.Time
	for {
		_ = Collect(a) // no log yet: `lab waf install` was not run, and the page says so
		if now := a.Now(); now.Sub(pruned) > 6*time.Hour {
			a.Store.PruneTraffic(now.Add(-keepDetails).Unix(), now.Add(-keepNumbers).Unix())
			pruned = now
		}
		select {
		case <-ctx.Done():
			return
		case <-tk.C:
		}
	}
}
