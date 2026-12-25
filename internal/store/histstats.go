package store

import (
	"database/sql"
	"os"
)

// HistoryStat: row count and oldest time of one history table.
type HistoryStat struct {
	Table  string `json:"id"`
	Rows   int64  `json:"rows"`
	Oldest int64  `json:"oldest"`
}

// histTables: the history tables and the name of their time column. The names are fixed in the code (not input), so it is safe to put them into SQL.
var histTables = []struct{ Table, Col string }{{"audit", "at"}, {"jobs", "at"}, {"metrics", "t"}, {"netm", "t"}, {"netq", "t"}, {"hw", "t"}}

// HistoryStats: only reads. An empty table gives Oldest 0.
func (s *Store) HistoryStats() []HistoryStat {
	out := make([]HistoryStat, 0, len(histTables))
	for _, t := range histTables {
		var n, old int64
		_ = s.DB.QueryRow("SELECT COUNT(*), COALESCE(MIN("+t.Col+"),0) FROM "+t.Table).Scan(&n, &old)
		out = append(out, HistoryStat{Table: t.Table, Rows: n, Oldest: old})
	}
	return out
}

// DiskBytes: size of the database file and of the WAL. 0 when it cannot be read (do not guess).
func (s *Store) DiskBytes() (db, wal int64) {
	var file string
	rows, err := s.DB.Query("PRAGMA database_list")
	if err != nil {
		return 0, 0
	}
	defer rows.Close()
	for rows.Next() {
		var seq int
		var name string
		var f sql.NullString
		if rows.Scan(&seq, &name, &f) == nil && name == "main" && f.Valid {
			file = f.String
		}
	}
	if file == "" {
		return 0, 0
	}
	if st, err := os.Stat(file); err == nil {
		db = st.Size()
	}
	if st, err := os.Stat(file + "-wal"); err == nil {
		wal = st.Size()
	}
	return db, wal
}
