package store

import (
	"fmt"
	"strings"
)

// Pagination contract for lists stored in the database (audit, jobs). It uses a cursor (the last id already seen), not an offset: new rows keep coming in at
// the front, and an offset would shift the pages while they are being read.

const (
	DefaultPageLimit = 25
	MaxPageLimit     = 200
)

// PageReq: a Limit outside 1..MaxPageLimit is forced to the bound; Cursor 0 = start with the newest; Q searches (case-insensitive) in the text columns.
type PageReq struct {
	Limit  int
	Cursor int64
	Q      string

	// A condition of the code itself, for rows that the reader may not see.
	only     string
	onlyArgs []any
}

// Page: Next > 0 means there is another page (send it as the cursor); Total = number of rows that match Q and that the reader may see.
type Page[T any] struct {
	Rows  []T   `json:"rows"`
	Next  int64 `json:"next"`
	Total int   `json:"total"`
}

func (p PageReq) limit() int {
	switch {
	case p.Limit <= 0:
		return DefaultPageLimit
	case p.Limit > MaxPageLimit:
		return MaxPageLimit
	}
	return p.Limit
}

// likePattern builds a safe LIKE pattern: % _ and \ in the input are treated as ordinary characters.
func likePattern(q string) string {
	r := strings.NewReplacer(`\`, `\\`, `%`, `\%`, `_`, `\_`)
	return "%" + r.Replace(strings.ToLower(Clean(q, 100))) + "%"
}

// where builds the WHERE clause for the text columns; cols are fixed column names from the code (not user input).
func (p PageReq) where(cols ...string) (string, []any) {
	var conds []string
	var args []any
	if p.only != "" {
		conds, args = append(conds, p.only), append(args, p.onlyArgs...)
	}
	if q := strings.TrimSpace(p.Q); q != "" {
		var ors []string
		pat := likePattern(q)
		for _, c := range cols {
			ors = append(ors, fmt.Sprintf("LOWER(%s) LIKE ? ESCAPE '\\'", c))
			args = append(args, pat)
		}
		conds = append(conds, "("+strings.Join(ors, " OR ")+")")
	}
	if len(conds) == 0 {
		return "", args
	}
	return " WHERE " + strings.Join(conds, " AND "), args
}

// paged runs the same pattern for every table ordered by descending id. scan reads one row (id is always the first column) and returns its value and its id.
func paged[T any](s *Store, table, cols string, textCols []string, p PageReq, scan func(rows interface{ Scan(...any) error }) (T, int64, error)) (Page[T], error) {
	out := Page[T]{Rows: []T{}}
	w, args := p.where(textCols...)
	if err := s.DB.QueryRow("SELECT COUNT(*) FROM "+table+w, args...).Scan(&out.Total); err != nil {
		return out, err
	}
	qargs := append([]any{}, args...)
	cond := w
	if p.Cursor > 0 {
		if cond == "" {
			cond = " WHERE id < ?"
		} else {
			cond += " AND id < ?"
		}
		qargs = append(qargs, p.Cursor)
	}
	lim := p.limit()
	qargs = append(qargs, lim+1) // one extra row to know whether there is another page
	rows, err := s.DB.Query("SELECT "+cols+" FROM "+table+cond+" ORDER BY id DESC LIMIT ?", qargs...)
	if err != nil {
		return out, err
	}
	defer rows.Close()
	var lastID int64
	for rows.Next() {
		v, id, err := scan(rows)
		if err != nil {
			return out, err
		}
		if len(out.Rows) == lim {
			out.Next = lastID
			break
		}
		out.Rows = append(out.Rows, v)
		lastID = id
	}
	return out, rows.Err()
}
