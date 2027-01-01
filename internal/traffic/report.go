package traffic

import (
	"bufio"
	"bytes"
	"compress/gzip"
	"encoding/json"
	"io"
	"maps"
	"net/http"
	"net/netip"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// The statistics of one site or of all sites together.

type point struct {
	T     int64 `json:"t"`
	Req   int64 `json:"req"`
	Views int64 `json:"views"`
	E5    int64 `json:"e5"`
}

type pageRow struct {
	Path  string `json:"path"` // "" = the pages that no longer fitted
	N     int64  `json:"n"`
	Views int64  `json:"views"`
	E5    int64  `json:"e5"`
	Avg   int64  `json:"avg_ms"`
	Max   int64  `json:"max_ms"`
}

type ipRow struct {
	IP string `json:"ip"`
	N  int64  `json:"n"`
}

type nameRow struct {
	Name string `json:"name"` // "" = the ones that no longer fitted, "?" = not recognized
	N    int64  `json:"n"`
}

type siteRow struct {
	Site     string `json:"site"`
	Req      int64  `json:"req"`
	Views    int64  `json:"views"`
	Visitors int64  `json:"visitors"`
	Bytes    int64  `json:"bytes"`
	E5       int64  `json:"e5"`
	Blocked  int64  `json:"blocked"`
}

type requestRow struct {
	T       int64  `json:"t"`
	Site    string `json:"site"`
	IP      string `json:"ip"`
	Method  string `json:"m"`
	Path    string `json:"path"` // without what follows the question mark
	Status  int    `json:"s"`
	MS      int64  `json:"ms"`
	Country string `json:"cc"`
	Agent   string `json:"agent"`
	Bot     bool   `json:"bot"`
	Rule    string `json:"rule"` // what the WAF refused it for, or ""
}

type report struct {
	On         bool                 `json:"on"`
	Days       int                  `json:"days"`
	First      int64                `json:"first"`       // the first hour with a visit
	Since      int64                `json:"since"`       // the first day with browsers, sources and countries: an older version did not count those
	Plain      int64                `json:"plain"`       // requests of this period that such a version counted: a number without anything else
	DetailDays int                  `json:"detail_days"` // pages and addresses are kept this long
	Requests   int64                `json:"requests"`
	Views      int64                `json:"views"`
	Visitors   int64                `json:"visitors"`
	Bytes      int64                `json:"bytes"`
	E4         int64                `json:"e4"`
	E5         int64                `json:"e5"`
	Avg        int64                `json:"avg_ms"`
	Blocked    int64                `json:"blocked"`
	Before     *before              `json:"before"` // the same hours of the period before it; null when those were not counted
	Series     []point              `json:"series"`
	Pages      []pageRow            `json:"pages"`
	Slow       []pageRow            `json:"slow"`
	Failing    []pageRow            `json:"failing"`
	IPs        []ipRow              `json:"ips"`
	By         map[string][]nameRow `json:"by"`
	Sites      []siteRow            `json:"sites"`
	Recent     []requestRow         `json:"recent"`
}

// before compares whole hours only, so that half an hour is not measured against a full one.
type before struct {
	Requests    int64 `json:"requests"`
	RequestsNow int64 `json:"requests_now"`
	Views       int64 `json:"views"`
	ViewsNow    int64 `json:"views_now"`
}

// period: the start of every column of the chart, and a function that finds the column of a moment.
type period struct {
	n      int
	since  int64
	back   int64 // the start of the period before it, which is as long
	starts []int64
}

var periods = []int{1, 7, 30, 90, 365}

// days reads ?days=. 1 is today, by the hour; 7 and 30 go by the day, 90 by the week and 365 by the month. All of them start at midnight.
func days(w http.ResponseWriter, r *http.Request, now time.Time) (period, bool) {
	q := r.URL.Query().Get("days")
	n, err := strconv.Atoi(q)
	if q == "" {
		n, err = 7, nil
	}
	if err != nil || !slices.Contains(periods, n) {
		core.WriteError(w, 400, "days: 1, 7, 30, 90, atau 365")
		return period{}, false
	}
	return newPeriod(n, now), true
}

func newPeriod(n int, now time.Time) period {
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	at, next, back := today, func(t time.Time) time.Time { return t.Add(time.Hour) }, -n
	switch n {
	case 1:
	case 90:
		at, next, back = today.AddDate(0, 0, 1-13*7), func(t time.Time) time.Time { return t.AddDate(0, 0, 7) }, -13*7
	case 365:
		at, next = time.Date(now.Year(), now.Month()-11, 1, 0, 0, 0, 0, now.Location()), func(t time.Time) time.Time { return t.AddDate(0, 1, 0) }
	default:
		at, next = today.AddDate(0, 0, 1-n), func(t time.Time) time.Time { return t.AddDate(0, 0, 1) }
	}
	p := period{n: n, since: at.Unix(), back: at.AddDate(0, 0, back).Unix()}
	for ; !at.After(now); at = next(at) {
		p.starts = append(p.starts, at.Unix())
	}
	return p
}

func (p period) column(t int64) int {
	i, ok := slices.BinarySearch(p.starts, t)
	if !ok {
		i--
	}
	return max(i, 0)
}

// reader keeps the first error, so that the queries can be written one below the other.
type reader struct {
	s   *store.Store
	err error
}

func (q *reader) rows(f func(scan func(...any) error) error, sql string, args ...any) {
	if q.err == nil {
		q.err = q.s.Rows(f, sql, args...)
	}
}

func (q *reader) one(to *int64, sql string, args ...any) {
	if q.err == nil {
		q.err = q.s.DB.QueryRow(sql, args...).Scan(to)
	}
}

// onlySite: the condition for one site, or for "" = all sites without the test copies: what is tried out there is not a visit. It takes the site twice. The names
// come from Copies, which keeps only those that are a site name.
func onlySite(copies core.Copies, site string) string {
	if site != "" || len(copies.By) == 0 {
		return " (?='' OR site=?)"
	}
	return " (?='' OR site=?) AND site NOT IN ('" + strings.Join(slices.Sorted(maps.Keys(copies.By)), "','") + "')"
}

func makeReport(a *core.App, site string, p period) (report, error) {
	_, logErr := os.Stat(LogFile(a))
	now, q := a.Now(), &reader{s: a.Store}
	copies, _ := a.Copies()
	only := onlySite(copies, site)
	here := only + " AND "
	d := report{On: logErr == nil, Days: p.n, DetailDays: KeepDays(a.Store), Series: []point{}, Pages: []pageRow{}, Slow: []pageRow{}, Failing: []pageRow{}, IPs: []ipRow{},
		By: map[string][]nameRow{}, Sites: []siteRow{}, Recent: []requestRow{}}
	for _, t := range p.starts { // hours and days without a visit are zero, not missing
		d.Series = append(d.Series, point{T: t})
	}
	q.one(&d.First, "SELECT COALESCE(MIN(t),0) FROM traffic WHERE"+only, site, site)
	q.one(&d.Since, "SELECT COALESCE(MIN(day),0) FROM traffic_dim WHERE"+only, site, site)
	var ms int64
	hour := now.Unix() - now.Unix()%3600
	cmp := before{}
	bySite := map[string]*siteRow{}
	at := func(name string) *siteRow {
		if bySite[name] == nil {
			bySite[name] = &siteRow{Site: name}
		}
		return bySite[name]
	}
	q.rows(func(scan func(...any) error) error {
		var name string
		var t int64
		var v store.Visits
		if err := scan(&name, &t, &v.Req, &v.Views, &v.E4, &v.E5, &v.Bytes, &v.MS); err != nil {
			return err
		}
		if t < p.since {
			if t < hour-(p.since-p.back) {
				cmp.Requests, cmp.Views = cmp.Requests+v.Req, cmp.Views+v.Views
			}
			return nil
		}
		if t < hour {
			cmp.RequestsNow, cmp.ViewsNow = cmp.RequestsNow+v.Req, cmp.ViewsNow+v.Views
		}
		d.Requests, d.Views, d.E4, d.E5, d.Bytes, ms = d.Requests+v.Req, d.Views+v.Views, d.E4+v.E4, d.E5+v.E5, d.Bytes+v.Bytes, ms+v.MS
		if c := p.column(t); c < len(d.Series) {
			x := &d.Series[c]
			x.Req, x.Views, x.E5 = x.Req+v.Req, x.Views+v.Views, x.E5+v.E5
		}
		s := at(name)
		s.Req, s.Views, s.Bytes, s.E5 = s.Req+v.Req, s.Views+v.Views, s.Bytes+v.Bytes, s.E5+v.E5
		return nil
	}, "SELECT site,t,req,views,e4,e5,bytes,ms FROM traffic WHERE"+here+"t>=?", site, site, p.back)
	if d.Requests > 0 {
		d.Avg = ms / d.Requests
	}
	var full int64 // every request has a status
	q.one(&full, "SELECT COALESCE(SUM(n),0) FROM traffic_dim WHERE"+here+"day>=? AND kind='status'", site, site, p.since)
	d.Plain = max(0, d.Requests-full)
	if d.First > 0 && d.First <= p.back && cmp.Requests > 0 {
		d.Before = &cmp
	}
	pages := func(to *[]pageRow, having, order string) {
		q.rows(func(scan func(...any) error) error {
			var x pageRow
			if err := scan(&x.Path, &x.N, &x.Views, &x.E5, &x.Avg, &x.Max); err != nil {
				return err
			}
			*to = append(*to, x)
			return nil
		}, "SELECT path,SUM(n) AS c,SUM(views) AS v,SUM(e5) AS e,SUM(ms)/SUM(n) AS a,MAX(maxms) FROM traffic_page WHERE"+here+"day>=? GROUP BY path HAVING "+having+" ORDER BY "+order+" LIMIT 10", site, site, p.since)
	}
	if d.Views > 0 {
		pages(&d.Pages, "v>0", "v DESC, path")
	} else {
		pages(&d.Pages, "1", "c DESC, path")
	}
	pages(&d.Slow, "path<>'' AND a>=300", "a DESC, path")
	pages(&d.Failing, "e>0", "e DESC, path")
	q.rows(func(scan func(...any) error) error {
		var x ipRow
		if err := scan(&x.IP, &x.N); err != nil {
			return err
		}
		d.IPs = append(d.IPs, x)
		return nil
	}, "SELECT ip,SUM(n) AS c FROM traffic_ip WHERE"+here+"day>=? GROUP BY ip ORDER BY c DESC, ip LIMIT 10", site, site, p.since)
	for _, kind := range []string{"from", "country", "browser", "system", "device", "who", "bot", "status"} {
		d.By[kind] = []nameRow{}
		q.rows(func(scan func(...any) error) error {
			var x nameRow
			if err := scan(&x.Name, &x.N); err != nil {
				return err
			}
			d.By[kind] = append(d.By[kind], x)
			return nil
		}, "SELECT name,SUM(n) AS c FROM traffic_dim WHERE"+here+"day>=? AND kind=? GROUP BY name ORDER BY c DESC, name LIMIT 12", site, site, p.since, kind)
	}
	q.one(&d.Visitors, "SELECT COUNT(DISTINCT ip) FROM traffic_ip WHERE"+here+"day>=? AND ip<>''", site, site, p.since)
	perSite := func(set func(*siteRow, int64), sql string) {
		q.rows(func(scan func(...any) error) error {
			var name string
			var n int64
			if err := scan(&name, &n); err != nil {
				return err
			}
			set(at(name), n)
			return nil
		}, sql, site, site, p.since)
	}
	perSite(func(s *siteRow, n int64) { s.Visitors = n }, "SELECT site,COUNT(DISTINCT ip) FROM traffic_ip WHERE"+here+"day>=? AND ip<>'' GROUP BY site")
	perSite(func(s *siteRow, n int64) { s.Blocked = n; d.Blocked += n }, "SELECT site,SUM(n) FROM waf_num WHERE"+here+"t>=? AND verdict<>'log' GROUP BY site")
	if site == "" {
		for _, s := range bySite {
			d.Sites = append(d.Sites, *s)
		}
		slices.SortFunc(d.Sites, func(x, y siteRow) int {
			if x.Req != y.Req {
				return int(y.Req - x.Req)
			}
			return strings.Compare(x.Site, y.Site)
		})
	}
	d.Recent = recentRequests(a, site)
	return d, q.err
}

// Site: the visits of one site.
func Site(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	if name, ok := a.SiteRead(w, r, false); ok {
		answer(a, w, r, name)
	}
}

// All: the visits of all sites together, and a row for each.
func All(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) { answer(a, w, r, "") }

func answer(a *core.App, w http.ResponseWriter, r *http.Request, site string) {
	p, ok := days(w, r, a.Now())
	if !ok {
		return
	}
	_ = Collect(a)
	d, err := makeReport(a, site, p)
	if err != nil {
		core.WriteError(w, 500, "gagal membaca statistik")
		return
	}
	core.WriteJSON(w, 200, d)
}

// lastCopy: the last n bytes of the newest rotated copy. A very large one is left alone: it would be unpacked again for every look at a page.
func lastCopy(a *core.App, n int) []byte {
	list, _ := filepath.Glob(LogFile(a) + ".*.gz")
	if len(list) == 0 {
		return nil
	}
	h, err := os.Open(slices.Max(list)) // the names end in the time of the rotation
	if err != nil {
		return nil
	}
	defer h.Close()
	fi, err := h.Stat()
	if err != nil || !fi.Mode().IsRegular() || fi.Size() > maxCopy {
		return nil
	}
	z, err := gzip.NewReader(h)
	if err != nil {
		return nil
	}
	piece, out, cut := make([]byte, 1<<20), []byte{}, false
	for err == nil {
		var k int
		k, err = z.Read(piece)
		if out = append(out, piece[:k]...); len(out) > n {
			out, cut = slices.Clone(out[len(out)-n:]), true
		}
	}
	if cut {
		_, out, _ = bytes.Cut(out, []byte{'\n'})
	}
	return out
}

// tail gives the lines at the end of the log, the oldest first. The log is emptied at night when it is large, so what is missing comes from the copy.
func tail(a *core.App, f func(l *line, site string)) {
	h, err := os.Open(LogFile(a))
	if err != nil {
		return
	}
	defer h.Close()
	fi, err := h.Stat()
	if err != nil {
		return
	}
	at := max(0, fi.Size()-tailBytes)
	raw, err := io.ReadAll(io.NewSectionReader(h, at, tailBytes))
	if err != nil {
		return
	}
	if at > 0 { // the first line is only a part of one
		_, raw, _ = bytes.Cut(raw, []byte{'\n'})
	} else if rest := tailBytes - len(raw); rest > 0 {
		raw = append(lastCopy(a, rest), raw...)
	}
	gone := a.Store.TrafficGone()
	for s := range bytes.SplitSeq(raw, []byte{'\n'}) {
		if l, site, ok := parseLine(s); ok && int64(l.T) > gone[site] {
			f(l, site)
		}
	}
}

func parseLine(s []byte) (*line, string, bool) {
	var l line
	if json.Unmarshal(s, &l) != nil {
		return nil, "", false
	}
	site, _, _ := strings.Cut(l.Host, ".")
	ip, err := netip.ParseAddr(l.IP)
	if err != nil || !core.SiteRE.MatchString(site) {
		return nil, "", false
	}
	l.IP = ip.Unmap().String()
	if !ccRE.MatchString(l.C) {
		l.C = ""
	}
	return &l, site, true
}

func rowOf(l *line, site string) requestRow {
	u, _, _ := strings.Cut(l.U, "?")
	who := parseAgent(l.A)
	x := requestRow{T: int64(l.T), Site: site, IP: l.IP, Method: clip(l.M, 10), Path: clip(core.CleanLog(u), 200), Status: l.S, MS: int64(l.D * 1000), Country: l.C, Agent: who.Browser + " · " + who.System}
	if who.Bot != "" {
		x.Agent, x.Bot = who.Bot, true
	}
	if l.stopped() && ruleRE.MatchString(l.R) {
		x.Rule = l.R
	}
	return x
}

var numberRE = regexp.MustCompile(`^[0-9a-f]{8}$`)

// FindRequest looks up the number that a visitor read on an error page, in the log and in its rotated copies, newest first.
func FindRequest(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	id := strings.ToLower(strings.TrimSpace(r.URL.Query().Get("id")))
	if !numberRE.MatchString(id) {
		core.WriteError(w, 400, "nomor permintaan: 8 huruf dan angka, seperti di halaman galat")
		return
	}
	out := map[string]any{"row": nil, "days": rawDays(a.Store)}
	for _, f := range rawFiles(a, "") {
		if f != LogFile(a) && !strings.HasPrefix(f, LogFile(a)+".") {
			continue
		}
		if x := findIn(f, id); x != nil {
			out["row"] = x
			break
		}
	}
	core.WriteJSON(w, 200, out)
}

func findIn(path, id string) *requestRow {
	h, err := os.Open(path)
	if err != nil {
		return nil
	}
	defer h.Close()
	var src io.Reader = h
	if strings.HasSuffix(path, ".gz") {
		z, err := gzip.NewReader(h)
		if err != nil {
			return nil
		}
		src = z
	}
	want, in := []byte(`"i":"`+id+`"`), bufio.NewReaderSize(src, 1<<20)
	for {
		s, err := in.ReadBytes('\n')
		if bytes.Contains(s, want) { // the address of a page can hold the same text, so the field itself decides
			if l, site, ok := parseLine(s); ok && l.I == id {
				x := rowOf(l, site)
				return &x
			}
		}
		if err != nil {
			return nil
		}
	}
}

func recentRequests(a *core.App, only string) []requestRow {
	out := []requestRow{}
	copies, _ := a.Copies()
	tail(a, func(l *line, site string) {
		// What was held back during an attack would push out everything else.
		if _, copied := copies.By[site]; only != "" && site != only || only == "" && copied || l.held() {
			return
		}
		out = append(out, rowOf(l, site))
	})
	slices.Reverse(out)
	return out[:min(len(out), maxRecent)]
}
