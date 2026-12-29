package store

// Whether each site answered (internal/sites/uptime.go): the number of checks per hour, and the outages. A time without a row was not recorded.
const uptimeSchema = `
CREATE TABLE IF NOT EXISTS uptime(site TEXT NOT NULL, t INTEGER NOT NULL, ok INTEGER NOT NULL, fail INTEGER NOT NULL, ms INTEGER NOT NULL,
  PRIMARY KEY(site, t)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS outage(site TEXT NOT NULL, start INTEGER NOT NULL, last INTEGER NOT NULL, back INTEGER NOT NULL, code INTEGER NOT NULL,
  PRIMARY KEY(site, start)) WITHOUT ROWID;
`

// The values of Outage.Back that are not a time.
const (
	OutageOpen = 0
	OutageLost = -1 // the site was down at the last check, and nobody looked after that
)

type (
	// Checks: MS is the sum over the checks that went well.
	Checks struct{ OK, Fail, MS int64 }
	Outage struct {
		Site  string `json:"-"`
		Start int64  `json:"start"` // the first check that failed
		Last  int64  `json:"last"`  // the last check that failed
		Back  int64  `json:"back"`  // when the site answered again, or OutageOpen or OutageLost
		Code  int    `json:"code"`  // the HTTP status of the first failure; 0 = no answer
	}
	HourChecks struct {
		T int64
		Checks
	}
	OutageSum struct {
		Site    string
		N       int
		Longest int64 // seconds
	}
)

// SaveUptime adds the checks to their hours and writes the outages as they are now, all or nothing.
func (s *Store) SaveUptime(hours map[SiteTime]Checks, outages []Outage) error {
	if len(hours)+len(outages) == 0 {
		return nil
	}
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	for k, c := range hours {
		if _, err := tx.Exec("INSERT INTO uptime(site,t,ok,fail,ms) VALUES(?,?,?,?,?) ON CONFLICT DO UPDATE SET ok=ok+excluded.ok, fail=fail+excluded.fail, ms=ms+excluded.ms", k.Site, k.T, c.OK, c.Fail, c.MS); err != nil {
			return err
		}
	}
	for _, o := range outages {
		if _, err := tx.Exec("INSERT INTO outage(site,start,last,back,code) VALUES(?,?,?,?,?) ON CONFLICT DO UPDATE SET last=excluded.last, back=excluded.back, code=excluded.code", o.Site, o.Start, o.Last, o.Back, o.Code); err != nil {
			return err
		}
	}
	return tx.Commit()
}

// Uptime: the recorded hours of a site between two moments, the oldest first.
func (s *Store) Uptime(site string, from, to int64) ([]HourChecks, error) {
	out := []HourChecks{}
	err := s.Rows(func(scan func(...any) error) error {
		var h HourChecks
		if err := scan(&h.T, &h.OK, &h.Fail, &h.MS); err != nil {
			return err
		}
		out = append(out, h)
		return nil
	}, "SELECT t,ok,fail,ms FROM uptime WHERE site=? AND t>=? AND t<=? ORDER BY t", site, from, to)
	return out, err
}

// UptimeSums: the same added up, for every site.
func (s *Store) UptimeSums(from, to int64) (map[string]Checks, error) {
	out := map[string]Checks{}
	err := s.Rows(func(scan func(...any) error) error {
		var site string
		var c Checks
		if err := scan(&site, &c.OK, &c.Fail, &c.MS); err != nil {
			return err
		}
		out[site] = c
		return nil
	}, "SELECT site,SUM(ok),SUM(fail),SUM(ms) FROM uptime WHERE t>=? AND t<=? GROUP BY site", from, to)
	return out, err
}

// UptimeSince: the first recorded hour of a site, 0 = none.
func (s *Store) UptimeSince(site string) int64 {
	var t int64
	_ = s.DB.QueryRow("SELECT COALESCE(MIN(t),0) FROM uptime WHERE site=?", site).Scan(&t)
	return t
}

// Outages: the newest first, at most limit of them, and how many there are.
func (s *Store) Outages(site string, from, to int64, limit int) (list []Outage, n int, err error) {
	const where = " FROM outage WHERE site=? AND last>=? AND start<=?"
	if err := s.DB.QueryRow("SELECT COUNT(*)"+where, site, from, to).Scan(&n); err != nil {
		return nil, 0, err
	}
	list = []Outage{}
	err = s.Rows(func(scan func(...any) error) error {
		o := Outage{Site: site}
		if err := scan(&o.Start, &o.Last, &o.Back, &o.Code); err != nil {
			return err
		}
		list = append(list, o)
		return nil
	}, "SELECT start,last,back,code"+where+" ORDER BY start DESC LIMIT ?", site, from, to, limit)
	return list, n, err
}

// OutageSums: per site with an outage between the two moments, the one with the longest outage first.
func (s *Store) OutageSums(from, to int64) ([]OutageSum, error) {
	out := []OutageSum{}
	err := s.Rows(func(scan func(...any) error) error {
		var o OutageSum
		if err := scan(&o.Site, &o.N, &o.Longest); err != nil {
			return err
		}
		out = append(out, o)
		return nil
	}, "SELECT site,COUNT(*),MAX(MAX(last,back)-start) AS longest FROM outage WHERE last>=? AND start<=? GROUP BY site ORDER BY longest DESC,site", from, to)
	return out, err
}

// ResumeOutages is for the start of the panel: an outage whose last check is no older than since goes on, any other one ends at its last check.
func (s *Store) ResumeOutages(since, now int64) ([]Outage, error) {
	if _, err := s.DB.Exec("UPDATE outage SET back=? WHERE back=? AND (last<? OR last>?)", OutageLost, OutageOpen, since, now); err != nil {
		return nil, err
	}
	out := []Outage{}
	err := s.Rows(func(scan func(...any) error) error {
		var o Outage
		if err := scan(&o.Site, &o.Start, &o.Last, &o.Code); err != nil {
			return err
		}
		out = append(out, o)
		return nil
	}, "SELECT site,start,last,code FROM outage WHERE back=?", OutageOpen)
	return out, err
}

// UptimeSites: the sites that something is recorded about.
func (s *Store) UptimeSites() ([]string, error) {
	out := []string{}
	err := s.Rows(func(scan func(...any) error) error {
		var site string
		if err := scan(&site); err != nil {
			return err
		}
		out = append(out, site)
		return nil
	}, "SELECT site FROM uptime UNION SELECT site FROM outage ORDER BY site")
	return out, err
}

// PruneUptime drops what is older. What a clock that was ahead left after the present stays, unseen: a clock that starts far behind would delete everything.
func (s *Store) PruneUptime(before int64) {
	_, _ = s.DB.Exec("DELETE FROM uptime WHERE t<?", before)
	_, _ = s.DB.Exec("DELETE FROM outage WHERE last<?", before)
}

func (s *Store) ForgetUptime(site string) {
	_, _ = s.DB.Exec("DELETE FROM uptime WHERE site=?", site)
	_, _ = s.DB.Exec("DELETE FROM outage WHERE site=?", site)
}
