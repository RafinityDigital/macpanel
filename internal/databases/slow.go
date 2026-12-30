package databases

import (
	"net/http"
	"regexp"
	"slices"
	"unicode/utf8"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

const (
	slowMax     = 50   // queries; same as ROWS_MAX in cli/labcli/dbslow.py
	slowTextMax = 1500 // characters; same as TEXT_MAX in cli/labcli/sqlmask.py
)

// valueLeft finds what may not be in a masked query: a quoted text, a number, or a character that can only stand inside quotes. the CLI masks the values; this is the
// second lock on the same door, because a query can hold data of customers. Same rule as LEAK in cli/labcli/sqlmask.py.
var valueLeft = regexp.MustCompile(`'|(?:^|[^A-Za-z0-9_$])[0-9]|[^ -~]`)

var slowStates = []string{"on", "off", "down", "missing", "denied", "unsupported"}

// SlowQuery is one kind of query in one database. What the engine does not keep is null.
type SlowQuery struct {
	DB        string  `json:"db"`
	Text      string  `json:"text"`
	Hidden    bool    `json:"hidden"` // the text could not be masked with certainty, so none of it is shown
	Count     int64   `json:"count"`
	TotalMS   float64 `json:"total_ms"`
	AvgMS     float64 `json:"avg_ms"`
	MaxMS     float64 `json:"max_ms"`
	RowsRead  *int64  `json:"rows_read"`
	RowsSent  int64   `json:"rows_sent"`
	BytesRead *int64  `json:"bytes_read"`
	Last      *int64  `json:"last"`
	Hint      string  `json:"hint"`
}

type SlowList struct {
	Engine    string      `json:"engine"`
	State     string      `json:"state"`
	Why       string      `json:"why"`
	Counts    string      `json:"counts"` // slow: only runs above the limit are counted; all: every run of a query that was above it once
	Threshold float64     `json:"threshold"`
	Restart   bool        `json:"restart"`
	Sites     []string    `json:"sites"` // use this engine, so a restart breaks their connections
	CanOn     bool        `json:"can_on"`
	CanOff    bool        `json:"can_off"`
	CanClear  bool        `json:"can_clear"`
	Since     *int64      `json:"since"`
	Cut       bool        `json:"cut"`
	More      int         `json:"more"`
	Items     []SlowQuery `json:"items"`
}

// ParseSlow reads the output of `macpanel db slow --json`. A text that still looks like it holds a value is hidden as a whole.
func ParseSlow(engine, out string) (SlowList, bool) {
	var l SlowList
	if !core.ParseLabJSON(out, &l) || l.Engine != engine || !slices.Contains(slowStates, l.State) {
		return SlowList{}, false
	}
	l.Items = l.Items[:min(len(l.Items), slowMax)]
	for i := range l.Items {
		q := &l.Items[i]
		if q.Hidden || len(q.Text) > slowTextMax || valueLeft.MatchString(q.Text) {
			q.Text, q.Hidden, q.Hint = "", true, ""
		}
		if utf8.RuneCountInString(q.DB) > 64 {
			q.DB = ""
		}
	}
	if l.Items == nil {
		l.Items = []SlowQuery{}
	}
	if l.Sites == nil {
		l.Sites = []string{}
	}
	return l, true
}

// SlowGet: GET /api/db/{engine}/slow. As closed as the log of an app: admins, and tokens with scope full.
func SlowGet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	if !core.AppLogOK(w, ss) {
		return
	}
	engine := r.PathValue("engine")
	if !ValidEngine(engine) {
		core.WriteError(w, 400, "mesin database tidak dikenal")
		return
	}
	res := a.RunLabTimeout([]string{"db", "slow", engine, "--json"}, "", 30e9)
	l, ok := ParseSlow(engine, res.Out)
	if res.Code != 0 || !ok {
		core.WriteError(w, 502, "gagal membaca query lambat")
		return
	}
	core.WriteJSON(w, 200, l)
}

// SlowSet: POST /api/db/{engine}/slow {action, confirm}. PostgreSQL restarts for on and off, clear throws the list away, and clear-log the log file of MySQL, and
// grant makes the account of the panel an administrator of PostgreSQL. So it always needs step-up and the name of the engine.
func SlowSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	engine := r.PathValue("engine")
	if !ValidEngine(engine) {
		core.WriteError(w, 400, "mesin database tidak dikenal")
		return
	}
	var in struct {
		Action  string `json:"action"`
		Confirm string `json:"confirm"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !slices.Contains([]string{"on", "off", "clear"}, in.Action) && (in.Action != "clear-log" || engine != "mysql") && (in.Action != "grant" || engine != "pgsql") {
		core.WriteError(w, 400, "aksi: on, off, clear, clear-log (hanya mysql), atau grant (hanya pgsql)")
		return
	}
	if in.Confirm != engine {
		core.WriteError(w, 400, "ketik ulang nama mesin ("+engine+") untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "db_slow", in.Action+" "+engine, []string{"db", "slow", engine, in.Action, "--yes"}, ""))
}
