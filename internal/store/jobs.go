package store

import (
	"database/sql"
	"errors"
	"regexp"
	"strings"
	"time"
)

// Job status. "antre" = waiting for its turn (long actions share one lock), "berjalan" = being run.
const (
	JobQueued  = "antre"
	JobRunning = "berjalan"
	// JobPartial: partly done (lab exits with code 3 for an action that supports it, e.g. update_apply).
	JobPartial = "sebagian"
)

var layerRE = regexp.MustCompile(`^\s*([0-9a-f]{12})\s+(?:Pulling fs layer|Waiting|Downloading|Verifying Checksum|Download complete|Extracting|Pull complete|Already exists)\b`)

// CompactProgress drops the repeated progress lines of a Docker image pull: only the last line of every layer is kept. One install can write hundreds of KB of
// nearly identical "Downloading ..." lines; the history only needs the end result.
func CompactProgress(out string) string {
	if !strings.Contains(out, "\n") {
		return out
	}
	lines := strings.Split(out, "\n")
	last := map[string]int{}
	for i, l := range lines {
		if m := layerRE.FindStringSubmatch(l); m != nil {
			last[m[1]] = i
		}
	}
	if len(last) == 0 {
		return out
	}
	keep := make([]string, 0, len(lines))
	for i, l := range lines {
		if m := layerRE.FindStringSubmatch(l); m != nil && last[m[1]] != i {
			continue
		}
		keep = append(keep, l)
	}
	return strings.Join(keep, "\n")
}

// FinishJob closes a job and records when it finished. The output is compacted (see CompactProgress).
func (s *Store) FinishJob(id int64, status string, code int, out string, now time.Time) {
	done := func(j *JobRow) { j.Status, j.Code, j.Output, j.Ended = status, code, CompactProgress(out), now.Unix() }
	if !s.mem.change(id, done) {
		j := JobRow{ID: id}
		done(&j)
		if s.writeResult(j) != nil {
			if row := s.GetJob(id); row != nil {
				done(row)
				s.mem.put(*row)
			}
			return
		}
	}
	s.saveMem()
}

// MarkJobStarted moves a job from antre to berjalan.
func (s *Store) MarkJobStarted(id int64, now time.Time) {
	if s.mem.change(id, func(j *JobRow) {
		if j.Status == JobQueued {
			j.Status, j.Started = JobRunning, now.Unix()
		}
	}) {
		return
	}
	_, _ = s.DB.Exec("UPDATE jobs SET status=?, started=? WHERE id=? AND status=?", JobRunning, now.Unix(), id, JobQueued)
}

// SetJobProgress saves the interim output while the job is running. It has no effect when the job has already finished.
func (s *Store) SetJobProgress(id int64, out string) {
	if s.mem.change(id, func(j *JobRow) {
		if j.Status == JobRunning {
			j.Output = out
		}
	}) {
		return
	}
	_, _ = s.DB.Exec("UPDATE jobs SET output=? WHERE id=? AND status=?", out, id, JobRunning)
}

// MarkStaleJobs marks jobs that are still antre/berjalan when the panel has just started (their process died together with the panel).
func (s *Store) MarkStaleJobs(now time.Time) {
	_, _ = s.DB.Exec("UPDATE jobs SET status='terputus', ended=? WHERE status IN ('berjalan','antre')", now.Unix())
	_, _ = s.DB.Exec("UPDATE hooks SET last_result='terputus' WHERE last_result='berjalan'")
}

const jobCols = "id,at,usr,action,status,code,output,started,ended,length(output)"

func scanJob(r interface{ Scan(...any) error }) (JobRow, error) {
	var j JobRow
	err := r.Scan(&j.ID, &j.At, &j.User, &j.Action, &j.Status, &j.Code, &j.Output, &j.Started, &j.Ended, &j.Size)
	return j, err
}

func (s *Store) GetJob(id int64) *JobRow {
	if j, ok := s.mem.get(id); ok {
		return &j
	}
	j, err := scanJob(s.DB.QueryRow("SELECT "+jobCols+" FROM jobs WHERE id=?", id))
	if err != nil {
		return nil
	}
	return &j
}

// LastJob: the newest job with one of these actions, or whose action begins with start (which holds no % or _). nil = there is none.
func (s *Store) LastJob(start string, actions ...string) *JobRow {
	args := []any{start + "%"}
	for _, x := range actions {
		args = append(args, Clean(x, 200)) // as AddJob stored it
	}
	var id int64
	if s.DB.QueryRow("SELECT id FROM jobs WHERE action LIKE ? OR action IN ("+strings.TrimSuffix(strings.Repeat("?,", len(actions)), ",")+") ORDER BY id DESC LIMIT 1", args...).Scan(&id) != nil {
		return nil
	}
	return s.GetJob(id)
}

// AddJob adds a job. berjalan: starts now; antre: not started yet; anything else counts as finished at once.
func (s *Store) AddJob(usr, action, status, output string, code int, now time.Time) int64 {
	j := JobRow{At: now.Unix(), User: usr, Action: Clean(action, 200), Status: status, Code: code, Output: CompactProgress(output)}
	switch status {
	case JobQueued:
	case JobRunning:
		j.Started = now.Unix()
	default:
		j.Started, j.Ended = now.Unix(), now.Unix()
	}
	id, err := s.insertJob(j)
	if err != nil {
		return s.mem.put(j)
	}
	s.saveMem()
	return id
}

type JobRow struct {
	ID      int64  `json:"id"`
	At      int64  `json:"at"`
	User    string `json:"user"`
	Action  string `json:"action"`
	Status  string `json:"status"`
	Code    int    `json:"code"`
	Output  string `json:"output"`
	Started int64  `json:"started"`
	Ended   int64  `json:"ended"`
	Size    int    `json:"size"`
	// Reason: the line that explains the failure (only in the list, only for a failed job). The full output comes from GetJob.
	Reason string `json:"reason,omitempty"`
}

// ListJobs returns the newest n jobs (without output).
func (s *Store) ListJobs(n int) []JobRow {
	pg, _ := s.JobsPage(PageReq{Limit: n})
	return pg.Rows
}

// ActiveJobs: jobs that are queued or running, oldest first (the order of their turn). Without output.
func (s *Store) ActiveJobs() []JobRow {
	rows, err := s.DB.Query("SELECT " + strings.Replace(jobCols, "output", "''", 1) + " FROM jobs WHERE status IN ('berjalan','antre') ORDER BY id LIMIT 50")
	if err != nil {
		return nil
	}
	defer rows.Close()
	var out []JobRow
	for rows.Next() {
		if j, err := scanJob(rows); err == nil {
			if _, ok := s.mem.get(j.ID); !ok { // in memory: it ended, but the database could not store that
				out = append(out, j)
			}
		}
	}
	for _, j := range s.mem.list(true) {
		j.Output = ""
		out = append(out, j.JobRow)
	}
	return out
}

// JobsPage: a page of the job history, newest first. Q searches in user, action and status (not in the output). The output is left out of the list on purpose
// (it can be hundreds of KB per row); get it through GetJob.
func (s *Store) JobsPage(p PageReq) (Page[JobRow], error) {
	// For a failed job, the end of its output is read to get the reason; only one line is sent.
	tail := "CASE WHEN status IN ('gagal','timeout','terputus','" + JobPartial + "') THEN substr(output,-6000) ELSE '' END"
	return paged(s, "jobs", strings.Replace(jobCols, "output", tail, 1), []string{"usr", "action", "status"}, p,
		func(r interface{ Scan(...any) error }) (JobRow, int64, error) {
			j, err := scanJob(r)
			if m, ok := s.mem.get(j.ID); ok {
				j = m
			}
			j.Reason, j.Output = FailReason(j.Output), ""
			return j, j.ID, err
		})
}

var (
	reasonLab  = regexp.MustCompile(`^(macpanel: |lab: |GAGAL)`) // lab: jobs from before 1.10.0
	reasonNext = regexp.MustCompile(`^(PERINGATAN KERAS:|MASALAH:|Error:|error:|fatal:|mise ERROR)`)
	ansiRE     = regexp.MustCompile("\x1b\\[[0-9;]*m")
)

// FailReason picks one line that explains the failure from the end of the job output: a refusal by lab or GAGAL (the last one), then the first item after
// "SEBAGIAN BERHASIL", then an error line from a tool, and finally the last line that is not empty.
func FailReason(out string) string {
	var lab, next, last, part string
	inPart := false
	for _, l := range strings.Split(ansiRE.ReplaceAllString(out, ""), "\n") {
		l = strings.TrimSpace(l)
		switch {
		case l == "", strings.HasPrefix(l, "LANJUT: "): // for the UI: the folder that the next step is about
			continue
		case reasonLab.MatchString(l):
			lab = l
		case strings.HasPrefix(l, "SEBAGIAN BERHASIL"):
			inPart, part = true, ""
		case inPart && part == "" && strings.HasPrefix(l, "- "):
			part = l[2:]
		case reasonNext.MatchString(l):
			next = l
		}
		last = l
	}
	for _, r := range []string{lab, part, next, last} {
		if r != "" {
			return Clean(r, 300)
		}
	}
	return ""
}

// PruneJobs drops finished jobs older than before, keeping the newest keepMin. Queued/running jobs are not touched.
func (s *Store) PruneJobs(before int64, keepMin int) (int64, error) {
	if keepMin < 1 {
		keepMin = 1
	}
	r, err := s.DB.Exec(`DELETE FROM jobs WHERE at<? AND status NOT IN ('berjalan','antre') AND id NOT IN (SELECT id FROM jobs ORDER BY id DESC LIMIT ?)`, before, keepMin)
	if err != nil {
		return 0, err
	}
	return r.RowsAffected()
}

// Job statuses that count as failed: the exit code is not 0, the time limit was exceeded, or the job was cut off because the panel stopped. "sebagian" counts
// as well: its result must be read and acted on.
var JobFailedStatuses = []string{"gagal", "timeout", "terputus", JobPartial}

// DeleteJob deletes one finished job. false when it does not exist or is still queued/running (its output is still being written).
func (s *Store) DeleteJob(id int64) (bool, error) {
	if id > memJobBase {
		return s.mem.drop(id), nil
	}
	r, err := s.DB.Exec("DELETE FROM jobs WHERE id=? AND status NOT IN (?,?)", id, JobRunning, JobQueued)
	if err != nil {
		return false, err
	}
	n, _ := r.RowsAffected()
	return n == 1, nil
}

// DeleteJobs deletes many jobs at once. scope "failed" = only the failed ones; "done" = all finished ones. Queued/running jobs are never deleted.
func (s *Store) DeleteJobs(scope string) (int64, error) {
	var r sql.Result
	var err error
	switch scope {
	case "failed":
		r, err = s.DB.Exec("DELETE FROM jobs WHERE status IN (?,?,?,?)", JobFailedStatuses[0], JobFailedStatuses[1], JobFailedStatuses[2], JobFailedStatuses[3])
	case "done":
		r, err = s.DB.Exec("DELETE FROM jobs WHERE status NOT IN (?,?)", JobRunning, JobQueued)
	default:
		return 0, errors.New("scope tidak dikenal")
	}
	if err != nil {
		return 0, err
	}
	return r.RowsAffected()
}
