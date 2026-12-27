package store

import (
	"database/sql"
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
`

// Someone who sends made-up addresses or pages must not fill the disk: above these numbers of rows per site and day (hits: per site and hour) the rest is added
// to one row without a name.
const (
	maxTrafficIPs   = 5000
	maxTrafficPages = 400
	maxHits         = 500
	OtherRow        = "" // the name of that row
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
	Visits   struct{ Req, E4, E5, Bytes, MS int64 }
	PageHits struct{ N, E5, MS, Max int64 }
	Hit      struct {
		N, Last  int64
		Path, UA string
	}
	// TrafficBatch: what was read from the log in one go.
	TrafficBatch struct {
		Hours map[SiteTime]*Visits
		IPs   map[SiteName]int64
		Pages map[SiteName]*PageHits
		Hits  map[HitKey]*Hit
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
	room := func(table, col string, k SiteTime, limit int64) bool {
		id := fmt.Sprint(table, k)
		if _, ok := count[id]; !ok {
			var n int64
			if err == nil {
				err = tx.QueryRow("SELECT COUNT(*) FROM "+table+" WHERE site=? AND "+col+"=?", k.Site, k.T).Scan(&n)
			}
			count[id] = n
		}
		count[id]++
		return count[id] <= limit
	}
	for k, v := range b.Hours {
		run(`INSERT INTO traffic(site,t,req,e4,e5,bytes,ms) VALUES(?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET req=req+excluded.req, e4=e4+excluded.e4,
			e5=e5+excluded.e5, bytes=bytes+excluded.bytes, ms=ms+excluded.ms`, k.Site, k.T, v.Req, v.E4, v.E5, v.Bytes, v.MS)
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
		if run("UPDATE traffic_page SET n=n+?, e5=e5+?, ms=ms+?, maxms=MAX(maxms,?) WHERE site=? AND day=? AND path=?", p.N, p.E5, p.MS, p.Max, k.Site, k.T, k.Name) == 0 {
			if !room("traffic_page", "day", k.SiteTime, maxTrafficPages) {
				k.Name = OtherRow
			}
			run(`INSERT INTO traffic_page(site,day,path,n,e5,ms,maxms) VALUES(?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET n=n+excluded.n, e5=e5+excluded.e5,
				ms=ms+excluded.ms, maxms=MAX(maxms,excluded.maxms)`, k.Site, k.T, k.Name, p.N, p.E5, p.MS, p.Max)
		}
	}
	for k, h := range b.Hits {
		if run("UPDATE waf_hit SET n=n+?, last=MAX(last,?), path=?, ua=? WHERE site=? AND t=? AND ip=? AND rule=? AND verdict=?", h.N, h.Last, h.Path, h.UA, k.Site, k.T, k.IP, k.Rule, k.Verdict) == 0 {
			if !room("waf_hit", "t", k.SiteTime, maxHits) {
				k.IP = OtherRow
			}
			run(`INSERT INTO waf_hit(site,t,ip,rule,verdict,n,last,path,ua) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT DO UPDATE SET n=n+excluded.n,
				last=MAX(last,excluded.last), path=excluded.path, ua=excluded.ua`, k.Site, k.T, k.IP, k.Rule, k.Verdict, h.N, h.Last, h.Path, h.UA)
		}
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
}

// ForgetTraffic drops everything about a site that was removed.
func (s *Store) ForgetTraffic(site string) {
	for _, t := range []string{"traffic", "traffic_ip", "traffic_page", "waf_hit"} {
		_, _ = s.DB.Exec("DELETE FROM "+t+" WHERE site=?", site)
	}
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
