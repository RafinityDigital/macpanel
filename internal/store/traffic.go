package store

import (
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
)

// Visits per site, added up from the nginx log (internal/traffic). Addresses and pages are kept per day, everything else per hour.
const trafficSchema = `
CREATE TABLE IF NOT EXISTS traffic(site TEXT NOT NULL, t INTEGER NOT NULL, req INTEGER NOT NULL, e4 INTEGER NOT NULL, e5 INTEGER NOT NULL,
  bytes INTEGER NOT NULL, ms INTEGER NOT NULL, PRIMARY KEY(site, t)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS traffic_ip(site TEXT NOT NULL, day INTEGER NOT NULL, ip TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(site, day, ip)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS traffic_page(site TEXT NOT NULL, day INTEGER NOT NULL, path TEXT NOT NULL, n INTEGER NOT NULL, e5 INTEGER NOT NULL,
  ms INTEGER NOT NULL, maxms INTEGER NOT NULL, PRIMARY KEY(site, day, path)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS waf_hit(site TEXT NOT NULL, t INTEGER NOT NULL, ip TEXT NOT NULL, rule TEXT NOT NULL, verdict TEXT NOT NULL,
  n INTEGER NOT NULL, last INTEGER NOT NULL, path TEXT NOT NULL, ua TEXT NOT NULL, PRIMARY KEY(site, t, ip, rule, verdict)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS waf_hit_t ON waf_hit(t);
CREATE TABLE IF NOT EXISTS traffic_dim(site TEXT NOT NULL, day INTEGER NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL, n INTEGER NOT NULL,
  PRIMARY KEY(site, day, kind, name)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS waf_num(site TEXT NOT NULL, t INTEGER NOT NULL, rule TEXT NOT NULL, verdict TEXT NOT NULL, n INTEGER NOT NULL,
  PRIMARY KEY(site, t, rule, verdict)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS waf_held(site TEXT NOT NULL, t INTEGER NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(site, t)) WITHOUT ROWID;
`

// TrafficMigrations add the newer columns to an old database.
var TrafficMigrations = []string{
	"ALTER TABLE traffic ADD COLUMN views INTEGER NOT NULL DEFAULT 0",
	"ALTER TABLE traffic_page ADD COLUMN views INTEGER NOT NULL DEFAULT 0",
	"ALTER TABLE waf_hit ADD COLUMN cc TEXT NOT NULL DEFAULT ''",
}

// fillWAFNumbers: before 1.5 there were only the hits with an address, so the long-term numbers start with what is left of those.
const fillWAFNumbers = "INSERT INTO waf_num SELECT site,t,rule,verdict,SUM(n) FROM waf_hit WHERE NOT EXISTS(SELECT 1 FROM waf_num) GROUP BY site,t,rule,verdict"

// DimAttack: the pages that the WAF stopped or logged. The other kinds hold no address and no page, so they are kept as long as the plain numbers.
const DimAttack = "attack"

// Someone who sends made-up addresses or pages must not fill the disk: above these numbers of rows per site and day (hits: per site and hour) the rest is added
// to one row without a name.
const (
	maxTrafficIPs   = 5000
	maxTrafficPages = 400
	maxHits         = 500
	maxDims         = 200 // per kind
	OtherRow        = ""  // the name of that row
)

type (
	SiteTime struct {
		Site string
		T    int64
	}
	SiteName struct {
		SiteTime
		Name string
	}
	HitKey struct {
		SiteTime
		IP, Rule, Verdict string
	}
	DimKey struct {
		SiteTime
		Kind, Name string
	}
	Visits   struct{ Req, Views, E4, E5, Bytes, MS int64 }
	PageHits struct{ N, Views, E5, MS, Max int64 }
	Hit      struct {
		N, Last      int64
		Path, UA, CC string
	}
	// TrafficBatch: what was read from the log in one go.
	TrafficBatch struct {
		Hours map[SiteTime]*Visits
		IPs   map[SiteName]int64
		Pages map[SiteName]*PageHits
		Hits  map[HitKey]*Hit
		Dims  map[DimKey]int64
		Held  map[SiteTime]int64 // per minute: requests that the page for a site under attack held back. Neither a visit nor refused, and only about right
	}
)

// AddTraffic stores a batch together with the position in the log, so that a crash neither loses nor repeats lines.
func (s *Store) AddTraffic(b TrafficBatch, posKey, pos string) error {
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	run := func(q string, args ...any) int64 {
		if err != nil {
			return 0
		}
		var r sql.Result
		if r, err = tx.Exec(q, args...); err != nil {
			return 0
		}
		n, _ := r.RowsAffected()
		return n
	}
	count := map[string]int64{}
	// room says whether a new row still fits; it counts once per group and then keeps the number itself.
	room := func(table, col string, k SiteTime, limit int64, kind ...any) bool {
		id := fmt.Sprint(table, k, kind)
		if _, ok := count[id]; !ok {
			var n int64
			if err == nil {
				err = tx.QueryRow("SELECT COUNT(*) FROM "+table+" WHERE site=? AND "+col+"=?", append([]any{k.Site, k.T}, kind...)...).Scan(&n)
			}
			count[id] = n
		}
		count[id]++
		return count[id] <= limit
	}
	for k, v := range b.Hours {
		run(`INSERT INTO traffic(site,t,req,views,e4,e5,bytes,ms) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET req=req+excluded.req, views=views+excluded.views,
			e4=e4+excluded.e4, e5=e5+excluded.e5, bytes=bytes+excluded.bytes, ms=ms+excluded.ms`, k.Site, k.T, v.Req, v.Views, v.E4, v.E5, v.Bytes, v.MS)
	}
	for k, n := range b.IPs {
		if run("UPDATE traffic_ip SET n=n+? WHERE site=? AND day=? AND ip=?", n, k.Site, k.T, k.Name) == 0 {
			if !room("traffic_ip", "day", k.SiteTime, maxTrafficIPs) {
				k.Name = OtherRow
			}
			run("INSERT INTO traffic_ip(site,day,ip,n) VALUES(?,?,?,?) ON CONFLICT DO UPDATE SET n=n+excluded.n", k.Site, k.T, k.Name, n)
		}
	}
	for k, p := range b.Pages {
		if run("UPDATE traffic_page SET n=n+?, views=views+?, e5=e5+?, ms=ms+?, maxms=MAX(maxms,?) WHERE site=? AND day=? AND path=?", p.N, p.Views, p.E5, p.MS, p.Max, k.Site, k.T, k.Name) == 0 {
			if !room("traffic_page", "day", k.SiteTime, maxTrafficPages) {
				k.Name = OtherRow
			}
			run(`INSERT INTO traffic_page(site,day,path,n,views,e5,ms,maxms) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET n=n+excluded.n, views=views+excluded.views,
				e5=e5+excluded.e5, ms=ms+excluded.ms, maxms=MAX(maxms,excluded.maxms)`, k.Site, k.T, k.Name, p.N, p.Views, p.E5, p.MS, p.Max)
		}
	}
	for k, n := range b.Dims {
		if run("UPDATE traffic_dim SET n=n+? WHERE site=? AND day=? AND kind=? AND name=?", n, k.Site, k.T, k.Kind, k.Name) == 0 {
			if !room("traffic_dim", "day=? AND kind", k.SiteTime, maxDims, k.Kind) {
				k.Name = OtherRow
			}
			run("INSERT INTO traffic_dim(site,day,kind,name,n) VALUES(?,?,?,?,?) ON CONFLICT DO UPDATE SET n=n+excluded.n", k.Site, k.T, k.Kind, k.Name, n)
		}
	}
	for k, h := range b.Hits {
		run("INSERT INTO waf_num(site,t,rule,verdict,n) VALUES(?,?,?,?,?) ON CONFLICT DO UPDATE SET n=n+excluded.n", k.Site, k.T, k.Rule, k.Verdict, h.N)
		if run("UPDATE waf_hit SET n=n+?, last=MAX(last,?), path=?, ua=?, cc=? WHERE site=? AND t=? AND ip=? AND rule=? AND verdict=?", h.N, h.Last, h.Path, h.UA, h.CC, k.Site, k.T, k.IP, k.Rule, k.Verdict) == 0 {
			if !room("waf_hit", "t", k.SiteTime, maxHits) {
				k.IP = OtherRow
			}
			run(`INSERT INTO waf_hit(site,t,ip,rule,verdict,n,last,path,ua,cc) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET n=n+excluded.n,
				last=MAX(last,excluded.last), path=excluded.path, ua=excluded.ua, cc=excluded.cc`, k.Site, k.T, k.IP, k.Rule, k.Verdict, h.N, h.Last, h.Path, h.UA, h.CC)
		}
	}
	for k, n := range b.Held {
		run("INSERT INTO waf_held(site,t,n) VALUES(?,?,?) ON CONFLICT DO UPDATE SET n=n+excluded.n", k.Site, k.T, n)
	}
	run("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", posKey, pos)
	if err != nil {
		return err
	}
	return tx.Commit()
}

// PruneTraffic: details (addresses, pages, hits) are kept shorter than the plain numbers.
func (s *Store) PruneTraffic(details, numbers int64) {
	_, _ = s.DB.Exec("DELETE FROM traffic WHERE t<?", numbers)
	_, _ = s.DB.Exec("DELETE FROM traffic_ip WHERE day<?", details)
	_, _ = s.DB.Exec("DELETE FROM traffic_page WHERE day<?", details)
	_, _ = s.DB.Exec("DELETE FROM waf_hit WHERE t<?", details)
	_, _ = s.DB.Exec("DELETE FROM waf_num WHERE t<?", numbers)
	_, _ = s.DB.Exec("DELETE FROM waf_held WHERE t<?", details) // a row per minute
	_, _ = s.DB.Exec("DELETE FROM traffic_dim WHERE day<? OR (kind='"+DimAttack+"' AND day<?)", numbers, details)
}

var trafficTables = []string{"traffic", "traffic_ip", "traffic_page", "traffic_dim", "waf_hit", "waf_num", "waf_held"}

// ForgetTraffic drops everything about a site; "" = about all sites.
func (s *Store) ForgetTraffic(site string) error {
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	for _, t := range trafficTables {
		if _, err := tx.Exec("DELETE FROM "+t+" WHERE ?='' OR site=?", site, site); err != nil {
			return err
		}
	}
	return tx.Commit()
}

const (
	keyGone  = "traffic_gone" // JSON: site -> unix time of its removal
	keepGone = 31 * 24 * 3600 // seconds; no line of the log is older
)

// TrafficGone: when a site with this name was removed last. What the log says about it up to then is about that site, not about a new one with the same name.
func (s *Store) TrafficGone() map[string]int64 {
	m := map[string]int64{}
	_ = json.Unmarshal([]byte(s.Setting(keyGone, "{}")), &m)
	return m
}

// RemoveTraffic is for a site that is gone: ForgetTraffic, and the lines that are still in the log do not count anymore.
func (s *Store) RemoveTraffic(site string, now int64) error {
	m := s.TrafficGone()
	for k, at := range m {
		if at < now-keepGone {
			delete(m, k)
		}
	}
	m[site] = now
	b, err := json.Marshal(m)
	if err != nil {
		return err
	}
	if err := s.SetSetting(keyGone, string(b)); err != nil {
		return err
	}
	return errors.Join(s.ForgetTraffic(site), s.ForgetGuard(site, now))
}

// Rows runs a read query and calls f for every row.
func (s *Store) Rows(f func(scan func(...any) error) error, q string, args ...any) error {
	rows, err := s.DB.Query(q, args...)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		if err := f(rows.Scan); err != nil {
			return err
		}
	}
	return rows.Err()
}
