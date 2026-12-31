package store

import (
	"encoding/json"
	"slices"
	"strconv"
	"strings"
)

// What the automatic blocking did, and when the emergency mode changed. A block is one row that also holds how it ended. These rows have the addresses of
// visitors, so they go away with the other visits: after the same number of days, with "delete data", and with their site.
const guardSchema = `
CREATE TABLE IF NOT EXISTS guard_event(id INTEGER PRIMARY KEY AUTOINCREMENT, t INTEGER NOT NULL, kind TEXT NOT NULL, ip TEXT NOT NULL DEFAULT '', cc TEXT NOT NULL DEFAULT '',
  sites TEXT NOT NULL DEFAULT '[]', n INTEGER NOT NULL DEFAULT 0, until INTEGER NOT NULL DEFAULT 0, why TEXT NOT NULL DEFAULT '', usr TEXT NOT NULL DEFAULT '',
  signs TEXT NOT NULL DEFAULT '[]', ended INTEGER NOT NULL DEFAULT 0, ended_by TEXT NOT NULL DEFAULT '', ended_how TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS guard_event_t ON guard_event(t);
CREATE INDEX IF NOT EXISTS guard_event_ip ON guard_event(ip, t);
CREATE TABLE IF NOT EXISTS form_use(site TEXT NOT NULL, page TEXT NOT NULL, field TEXT NOT NULL, kind TEXT NOT NULL, ip TEXT NOT NULL, first INTEGER NOT NULL, last INTEGER NOT NULL,
  PRIMARY KEY(site,page,field,kind,ip)) WITHOUT ROWID;
`

const (
	GuardBlock = "block"
	GuardAgain = "again" // blocked again soon after the last time, so for longer

	maxGuardRows = 3000 // somebody with many addresses must not fill the disk
	keyGuardFrom = "guard_from"
)

const isBan = "kind IN ('" + GuardBlock + "','" + GuardAgain + "')"

// GuardSign is one request that made the counter go up.
type GuardSign struct {
	T      int64  `json:"t"`
	Site   string `json:"site"`
	What   string `json:"what"`
	Path   string `json:"path"`
	Status int    `json:"status"`          // 0 = not known
	Field  string `json:"field,omitempty"` // of a form: the name of the field and the kind of finding, never what was sent
	Kind   string `json:"kind,omitempty"`
}

type GuardEvent struct {
	ID, T    int64
	Kind     string
	IP, CC   string
	Sites    []string
	N, Until int64
	Why      string
	User     string
	Signs    []GuardSign
	Ended    int64 // 0 = it ran, or runs, until Until
	EndedBy  string
	EndedHow string
}

func jsonList[T any](v []T) string {
	if len(v) == 0 {
		return "[]"
	}
	b, err := json.Marshal(v)
	if err != nil {
		return "[]"
	}
	return string(b)
}

// AddGuard stores what happened in one go and drops the oldest rows above the limit.
func (s *Store) AddGuard(list ...GuardEvent) error {
	if len(list) == 0 {
		return nil
	}
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	for _, e := range list {
		if _, err := tx.Exec("INSERT INTO guard_event(t,kind,ip,cc,sites,n,until,why,usr,signs) VALUES(?,?,?,?,?,?,?,?,?,?)",
			e.T, e.Kind, e.IP, e.CC, jsonList(e.Sites), e.N, e.Until, e.Why, Clean(e.User, 40), jsonList(e.Signs)); err != nil {
			return err
		}
	}
	if _, err := tx.Exec("DELETE FROM guard_event WHERE id<=(SELECT id FROM guard_event ORDER BY id DESC LIMIT 1 OFFSET ?)", maxGuardRows); err != nil {
		return err
	}
	return tx.Commit()
}

const guardCols = "id,t,kind,ip,cc,sites,n,until,why,usr,signs,ended,ended_by,ended_how"

func (s *Store) guardRows(q string, args ...any) ([]GuardEvent, error) {
	out := []GuardEvent{}
	err := s.Rows(func(scan func(...any) error) error {
		var e GuardEvent
		var sites, signs string
		if err := scan(&e.ID, &e.T, &e.Kind, &e.IP, &e.CC, &sites, &e.N, &e.Until, &e.Why, &e.User, &signs, &e.Ended, &e.EndedBy, &e.EndedHow); err != nil {
			return err
		}
		_ = json.Unmarshal([]byte(sites), &e.Sites)
		_ = json.Unmarshal([]byte(signs), &e.Signs)
		out = append(out, e)
		return nil
	}, "SELECT "+guardCols+" FROM guard_event "+q, args...)
	return out, err
}

// GuardEvents: what began or ended since then, the newest first.
func (s *Store) GuardEvents(since, now int64, limit int) ([]GuardEvent, error) {
	const last = "MAX(t, CASE WHEN ended>0 THEN ended WHEN until<=? THEN until ELSE t END)"
	return s.guardRows("WHERE "+last+">=? ORDER BY "+last+" DESC, id DESC LIMIT ?", now, since, now, limit)
}

// GuardOpen: the blocks that should still be in effect at this moment.
func (s *Store) GuardOpen(now int64) ([]GuardEvent, error) {
	return s.guardRows("WHERE "+isBan+" AND ended=0 AND until>? ORDER BY id", now)
}

// EndGuard writes down that blocks were lifted before their time.
func (s *Store) EndGuard(ids []int64, user, how string, now int64) error {
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	for _, id := range ids {
		if _, err := tx.Exec("UPDATE guard_event SET ended=?,ended_by=?,ended_how=? WHERE id=? AND ended=0", now, Clean(user, 40), how, id); err != nil {
			return err
		}
	}
	return tx.Commit()
}

// GuardRepeated: blocked by itself since then, and not let go by the owner.
func (s *Store) GuardRepeated(ip string, since int64) bool {
	var n int
	return s.DB.QueryRow("SELECT COUNT(*) FROM guard_event WHERE ip=? AND t>=? AND ended=0 AND "+isBan, ip, since).Scan(&n) == nil && n > 0
}

// GuardCount: the addresses that were blocked since then and that nobody let go.
func (s *Store) GuardCount(since int64) (n int, err error) {
	err = s.DB.QueryRow("SELECT COUNT(DISTINCT ip) FROM guard_event WHERE t>=? AND ended=0 AND "+isBan, since).Scan(&n)
	return n, err
}

// GuardNews: how many addresses were blocked after the row `after`, and the last row now.
func (s *Store) GuardNews(after int64) (n int, last int64, err error) {
	err = s.DB.QueryRow("SELECT COUNT(DISTINCT CASE WHEN id>? AND "+isBan+" THEN ip END), COALESCE(MAX(id),0) FROM guard_event", after).Scan(&n, &last)
	return n, last, err
}

// GuardFrom: the owner deleted the data of the visitors then. The audit log itself cannot be cut, so the history leaves out what is older.
func (s *Store) GuardFrom() int64 {
	at, _ := strconv.ParseInt(s.Setting(keyGuardFrom, "0"), 10, 64)
	return at
}

// FormUse: a visitor without any other sign of an attack sent something that the rules take for this kind of attack, in this field of this page.
type FormUse struct {
	Site, Page, Field, Kind, IP string
	First, Last                 int64
}

func (s *Store) FormUses() ([]FormUse, error) {
	out := []FormUse{}
	err := s.Rows(func(scan func(...any) error) error {
		var x FormUse
		if err := scan(&x.Site, &x.Page, &x.Field, &x.Kind, &x.IP, &x.First, &x.Last); err != nil {
			return err
		}
		out = append(out, x)
		return nil
	}, "SELECT site,page,field,kind,ip,first,last FROM form_use")
	return out, err
}

// SetFormUses replaces what is known about these fields. A key of the map is an entry without an address; an empty list deletes it.
func (s *Store) SetFormUses(m map[FormUse][]FormUse) error {
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	for k, list := range m {
		if _, err := tx.Exec("DELETE FROM form_use WHERE site=? AND page=? AND field=? AND kind=?", k.Site, k.Page, k.Field, k.Kind); err != nil {
			return err
		}
		for _, x := range list {
			if _, err := tx.Exec("INSERT INTO form_use(site,page,field,kind,ip,first,last) VALUES(?,?,?,?,?,?,?)", k.Site, k.Page, k.Field, k.Kind, x.IP, x.First, x.Last); err != nil {
				return err
			}
		}
	}
	return tx.Commit()
}

func (s *Store) PruneGuard(before int64) {
	_, _ = s.DB.Exec("DELETE FROM form_use WHERE last<?", before)
	_, _ = s.DB.Exec("DELETE FROM guard_event WHERE t<? AND until<?", before, before)
}

// ForgetGuard drops what the history says about a site; "" = everything. An address that also came by at another site stays, with what it did there.
func (s *Store) ForgetGuard(site string, now int64) error {
	if _, err := s.DB.Exec("DELETE FROM form_use WHERE ?='' OR site=?", site, site); err != nil {
		return err
	}
	if site == "" {
		if _, err := s.DB.Exec("DELETE FROM guard_event"); err != nil {
			return err
		}
		return s.SetSetting(keyGuardFrom, strconv.FormatInt(now, 10))
	}
	rows, err := s.guardRows("WHERE sites LIKE ?", `%"`+site+`"%`)
	if err != nil {
		return err
	}
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	for _, e := range rows {
		e.Sites = slices.DeleteFunc(e.Sites, func(n string) bool { return n == site })
		e.Signs = slices.DeleteFunc(e.Signs, func(x GuardSign) bool { return x.Site == site })
		if len(e.Sites) == 0 {
			_, err = tx.Exec("DELETE FROM guard_event WHERE id=?", e.ID)
		} else {
			_, err = tx.Exec("UPDATE guard_event SET sites=?,signs=? WHERE id=?", jsonList(e.Sites), jsonList(e.Signs), e.ID)
		}
		if err != nil {
			return err
		}
	}
	return tx.Commit()
}

// AuditDone: the finished actions of these kinds since then, the newest first.
func (s *Store) AuditDone(since int64, limit int, actions ...string) ([]AuditRow, error) {
	args := []any{since}
	for _, x := range actions {
		args = append(args, x)
	}
	out := []AuditRow{}
	err := s.Rows(func(scan func(...any) error) error {
		var r AuditRow
		if err := scan(&r.ID, &r.At, &r.User, &r.Action, &r.Detail); err != nil {
			return err
		}
		r.Detail = strings.TrimSuffix(r.Detail, " -> ok")
		out = append(out, r)
		return nil
	}, "SELECT id,at,usr,action,detail FROM audit WHERE at>=? AND action IN ("+strings.TrimSuffix(strings.Repeat("?,", len(actions)), ",")+") AND detail LIKE '% -> ok' ORDER BY id DESC LIMIT ?", append(args, limit)...)
	return out, err
}

// LastActor: who started this action last, "" when nobody did since then.
func (s *Store) LastActor(action, detail string, since int64) string {
	var usr string
	_ = s.DB.QueryRow("SELECT usr FROM audit WHERE action=? AND detail LIKE ?||' -> %' AND at>=? ORDER BY id DESC LIMIT 1", action, detail, since).Scan(&usr)
	return usr
}
