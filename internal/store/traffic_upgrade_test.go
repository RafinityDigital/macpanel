package store

import (
	"path/filepath"
	"testing"
)

// The tables as 1.4 made them, with data, must open and keep their numbers.
func TestTrafficTablesOfAnOlderVersionAreBroughtUpToDate(t *testing.T) {
	f := filepath.Join(t.TempDir(), "p", "panel.db")
	s, err := OpenStore(f)
	if err != nil {
		t.Fatal(err)
	}
	for _, q := range []string{
		"DROP TABLE traffic", "DROP TABLE traffic_page", "DROP TABLE waf_hit", "DROP TABLE waf_num", "DROP TABLE traffic_dim",
		"CREATE TABLE traffic(site TEXT NOT NULL, t INTEGER NOT NULL, req INTEGER NOT NULL, e4 INTEGER NOT NULL, e5 INTEGER NOT NULL, bytes INTEGER NOT NULL, ms INTEGER NOT NULL, PRIMARY KEY(site, t)) WITHOUT ROWID",
		"CREATE TABLE traffic_page(site TEXT NOT NULL, day INTEGER NOT NULL, path TEXT NOT NULL, n INTEGER NOT NULL, e5 INTEGER NOT NULL, ms INTEGER NOT NULL, maxms INTEGER NOT NULL, PRIMARY KEY(site, day, path)) WITHOUT ROWID",
		"CREATE TABLE waf_hit(site TEXT NOT NULL, t INTEGER NOT NULL, ip TEXT NOT NULL, rule TEXT NOT NULL, verdict TEXT NOT NULL, n INTEGER NOT NULL, last INTEGER NOT NULL, path TEXT NOT NULL, ua TEXT NOT NULL, PRIMARY KEY(site, t, ip, rule, verdict)) WITHOUT ROWID",
		"INSERT INTO traffic VALUES('a',3600,7,0,0,1,1)", "INSERT INTO waf_hit VALUES('a',3600,'x','ip','ip',4,1,'','')", "INSERT INTO waf_hit VALUES('a',3600,'y','ip','ip',5,1,'','')",
	} {
		if _, err := s.DB.Exec(q); err != nil {
			t.Fatal(q, err)
		}
	}
	for range 2 { // the second start must not add them again
		_ = s.DB.Close()
		if s, err = OpenStore(f); err != nil {
			t.Fatal(err)
		}
	}
	var req, views, n int64
	if err := s.DB.QueryRow("SELECT req,views,(SELECT SUM(n) FROM waf_num) FROM traffic").Scan(&req, &views, &n); err != nil || req != 7 || views != 0 || n != 9 {
		t.Fatal(req, views, n, err)
	}
	k := SiteTime{"a", 3600}
	if err := s.AddTraffic(TrafficBatch{Hours: map[SiteTime]*Visits{k: {Req: 1, Views: 1}}, Dims: map[DimKey]int64{{k, "browser", "Chrome"}: 2}}, "p", "1"); err != nil {
		t.Fatal(err)
	}
}

func TestMadeUpNamesDoNotFillTheDisk(t *testing.T) {
	s, err := OpenStore(filepath.Join(t.TempDir(), "p", "panel.db"))
	if err != nil {
		t.Fatal(err)
	}
	k := SiteTime{"a", 86400}
	b := TrafficBatch{Dims: map[DimKey]int64{}}
	for i := range maxDims + 50 {
		b.Dims[DimKey{k, "from", string(rune('a'+i%26)) + string(rune('0'+i/26))}] = 1
	}
	b.Dims[DimKey{k, "browser", "Chrome"}] = 1
	for range 2 {
		if err := s.AddTraffic(b, "p", "1"); err != nil {
			t.Fatal(err)
		}
	}
	var rows, sum, other int64
	if err := s.DB.QueryRow("SELECT COUNT(*),SUM(n) FROM traffic_dim").Scan(&rows, &sum); err != nil || rows != maxDims+2 || sum != 2*(maxDims+51) {
		t.Fatal(rows, sum, err)
	}
	if err := s.DB.QueryRow("SELECT n FROM traffic_dim WHERE name=''").Scan(&other); err != nil || other != 100 {
		t.Fatal(other, err)
	}
}
