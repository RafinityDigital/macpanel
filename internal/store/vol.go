package store

import "math"

const volSchema = `
CREATE TABLE IF NOT EXISTS volm(t INTEGER NOT NULL, mount TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,
  total INTEGER NOT NULL, used INTEGER NOT NULL, PRIMARY KEY(t, mount));
`

// VolPoint: the usage of one extra disk at one point in time.
type VolPoint struct {
	Mount, Name, Kind string
	Total, Used       uint64
}

// AddVols stores one sample for every disk. A disk without a size (could not be read) is skipped: zero is not data.
func (s *Store) AddVols(t int64, vols []VolPoint) {
	for _, v := range vols {
		if v.Total == 0 || v.Used > v.Total || v.Mount == "" {
			continue
		}
		_, _ = s.DB.Exec("INSERT OR REPLACE INTO volm(t,mount,name,kind,total,used) VALUES(?,?,?,?,?,?)",
			t, Clean(v.Mount, 200), Clean(v.Name, 80), Clean(v.Kind, 20), int64(v.Total), int64(v.Used))
	}
}

// VolSeries: history of one disk. Points = [bucket time, average percent used]; Last* come from its last sample.
type VolSeries struct {
	Mount  string       `json:"mount"`
	Name   string       `json:"name"`
	Kind   string       `json:"kind"`
	Points [][2]float64 `json:"points"`
	LastT  int64        `json:"last_t"`
	Total  uint64       `json:"total"`
	Used   uint64       `json:"used"`
}

// VolSeriesAll returns all disks that have samples since `since`, sorted by name. Always a slice (not nil).
func (s *Store) VolSeriesAll(since, bucket int64) []VolSeries {
	out := []VolSeries{}
	idx := map[string]int{}
	last, err := s.DB.Query("SELECT v.mount, v.name, v.kind, v.t, v.total, v.used FROM volm v JOIN (SELECT mount, MAX(t) mt FROM volm WHERE t>=? GROUP BY mount) m ON v.mount=m.mount AND v.t=m.mt ORDER BY v.name COLLATE NOCASE, v.mount", since)
	if err != nil {
		return out
	}
	for last.Next() {
		var v VolSeries
		var total, used int64
		if last.Scan(&v.Mount, &v.Name, &v.Kind, &v.LastT, &total, &used) == nil && total > 0 && used >= 0 {
			v.Total, v.Used, v.Points = uint64(total), uint64(used), [][2]float64{}
			idx[v.Mount] = len(out)
			out = append(out, v)
		}
	}
	_ = last.Close()
	rows, err := s.DB.Query("SELECT mount, (t/?)*? AS b, AVG(100.0*used/total) FROM volm WHERE t>=? AND total>0 GROUP BY mount, b ORDER BY mount, b", bucket, bucket, since)
	if err != nil {
		return out
	}
	defer rows.Close()
	for rows.Next() {
		var m string
		var b int64
		var pct float64
		if rows.Scan(&m, &b, &pct) != nil {
			continue
		}
		if i, ok := idx[m]; ok {
			out[i].Points = append(out[i].Points, [2]float64{float64(b), math.Round(pct*10) / 10})
		}
	}
	return out
}

func (s *Store) PruneVols(before int64) {
	_, _ = s.DB.Exec("DELETE FROM volm WHERE t<?", before)
}
