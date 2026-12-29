package store

// Which version of MacPanel ran on this Mac from when on, and the updates that did not work out (internal/updates/history.go).
const installSchema = `
CREATE TABLE IF NOT EXISTS panel_versions(id INTEGER PRIMARY KEY, at INTEGER NOT NULL, version TEXT NOT NULL, hash TEXT NOT NULL, built INTEGER NOT NULL,
  result TEXT NOT NULL, error TEXT NOT NULL, prev TEXT NOT NULL, run INTEGER NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS pv_run ON panel_versions(run) WHERE run>0;
`

// maxInstalls: far more than anybody updates; a developer builds many times a day.
const maxInstalls = 1000

const (
	Installed = "ok"
	UpdateCut = "cut"
)

// PanelVersion: Run 0 = this version started; otherwise an update to it that failed, and Run is when that update began.
type PanelVersion struct {
	At      int64
	Version string
	Commit  string
	Built   int64
	Result  string
	Error   string
	From    string
	Run     int64
}

const addInstall = "INSERT INTO panel_versions(at,version,hash,built,result,error,prev,run) "

// SeedPanelVersions fills the table once, while it is empty.
func (s *Store) SeedPanelVersions(rows []PanelVersion) error {
	tx, err := s.DB.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	var n int
	if err := tx.QueryRow("SELECT COUNT(*) FROM panel_versions").Scan(&n); err != nil || n > 0 {
		return err
	}
	for _, v := range rows {
		if _, err := tx.Exec(addInstall+"VALUES(?,?,?,?,?,'','',0)", v.At, v.Version, v.Commit, v.Built, Installed); err != nil {
			return err
		}
	}
	return tx.Commit()
}

// AddPanelVersion records the version that is running, unless it is the one that was recorded last. One statement, so that two callers cannot both add it.
func (s *Store) AddPanelVersion(v PanelVersion) error {
	_, err := s.DB.Exec(addInstall+`SELECT ?,?,?,?,?,'','',0 WHERE NOT EXISTS
	  (SELECT 1 FROM panel_versions WHERE id=(SELECT MAX(id) FROM panel_versions WHERE run=0) AND version=? AND hash=?)`, v.At, v.Version, v.Commit, v.Built, Installed, v.Version, v.Commit)
	if err == nil {
		_, err = s.DB.Exec("DELETE FROM panel_versions WHERE id<=(SELECT MAX(id) FROM panel_versions)-?", maxInstalls)
	}
	return err
}

// AddFailedUpdate records an update once. Only one that seemed cut off can still get another result: a Mac that was asleep goes on with it.
func (s *Store) AddFailedUpdate(v PanelVersion) error {
	_, err := s.DB.Exec(addInstall+`VALUES(?,?,'',0,?,?,?,?) ON CONFLICT(run) WHERE run>0 DO UPDATE SET at=excluded.at, result=excluded.result, error=excluded.error
	  WHERE result='`+UpdateCut+`' AND excluded.result<>'`+UpdateCut+`'`, v.At, v.Version, v.Result, v.Error, v.From, v.Run)
	return err
}

// ForgetCutUpdate: the update that seemed cut off worked after all.
func (s *Store) ForgetCutUpdate(run int64) error {
	_, err := s.DB.Exec("DELETE FROM panel_versions WHERE run=? AND run>0 AND result=?", run, UpdateCut)
	return err
}

// PanelVersions: in the order in which they were recorded, which a clock that was set back does not change.
func (s *Store) PanelVersions() ([]PanelVersion, error) {
	out := []PanelVersion{}
	err := s.Rows(func(scan func(...any) error) error {
		var v PanelVersion
		if err := scan(&v.At, &v.Version, &v.Commit, &v.Built, &v.Result, &v.Error, &v.From, &v.Run); err != nil {
			return err
		}
		out = append(out, v)
		return nil
	}, "SELECT at,version,hash,built,result,error,prev,run FROM panel_versions ORDER BY id")
	return out, err
}
