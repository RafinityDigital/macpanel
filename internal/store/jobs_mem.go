package store

import (
	"slices"
	"sync"
)

// memJobs keeps the jobs that the database could not store. That happens on a full disk, which is exactly when Cleanup is used: the command runs all the same,
// so its progress and its result have to stay readable. The rows go to the database as soon as it takes them, and are gone when the panel restarts.
type memJobs struct {
	mu   sync.Mutex
	last int64
	rows map[int64]memJob
}

type memJob struct {
	JobRow
	saved bool // written to the history under another number; kept for whoever is following this one
}

// memJobBase: numbers of jobs without a row in the database start above this. Far above any real number, and still exact in JavaScript.
const memJobBase int64 = 1 << 40

// memJobKeep: how many finished jobs stay in memory.
const memJobKeep = 50

func (j *JobRow) active() bool { return j.Status == JobQueued || j.Status == JobRunning }

// put stores a job, and gives it a number when it has none.
func (m *memJobs) put(j JobRow) int64 {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.rows == nil {
		m.rows = map[int64]memJob{}
	}
	if j.ID == 0 {
		m.last++
		j.ID = memJobBase + m.last
	}
	j.Size = len(j.Output)
	m.rows[j.ID] = memJob{JobRow: j}
	if done := m.sorted(false); len(done) > memJobKeep {
		delete(m.rows, done[0].ID)
	}
	return j.ID
}

func (m *memJobs) get(id int64) (JobRow, bool) {
	m.mu.Lock()
	defer m.mu.Unlock()
	j, ok := m.rows[id]
	return j.JobRow, ok
}

// change edits a job; false when it is not in memory.
func (m *memJobs) change(id int64, edit func(*JobRow)) bool {
	m.mu.Lock()
	defer m.mu.Unlock()
	j, ok := m.rows[id]
	if ok {
		edit(&j.JobRow)
		j.Size = len(j.Output)
		m.rows[id] = j
	}
	return ok
}

// drop removes a finished job; false when it does not exist or is still active.
func (m *memJobs) drop(id int64) bool {
	m.mu.Lock()
	defer m.mu.Unlock()
	j, ok := m.rows[id]
	if !ok || j.active() {
		return false
	}
	delete(m.rows, id)
	return true
}

// list returns the jobs that are active, or the ones that are not, oldest first.
func (m *memJobs) list(active bool) []memJob {
	m.mu.Lock()
	defer m.mu.Unlock()
	return m.sorted(active)
}

func (m *memJobs) sorted(active bool) []memJob {
	var out []memJob
	for _, j := range m.rows {
		if j.active() == active {
			out = append(out, j)
		}
	}
	slices.SortFunc(out, func(a, b memJob) int { return int(a.ID - b.ID) })
	return out
}

// saveMem writes the finished jobs in memory to the database and stops at the first refusal: the disk is still full.
func (s *Store) saveMem() {
	for _, j := range s.mem.list(false) {
		if j.saved {
			continue
		}
		if j.ID < memJobBase {
			if s.writeResult(j.JobRow) != nil {
				return
			}
			s.mem.drop(j.ID)
			continue
		}
		if _, err := s.insertJob(j.JobRow); err != nil {
			return
		}
		s.mem.mu.Lock()
		j.saved = true
		s.mem.rows[j.ID] = j
		s.mem.mu.Unlock()
	}
}

func (s *Store) insertJob(j JobRow) (int64, error) {
	r, err := s.DB.Exec("INSERT INTO jobs(at,usr,action,status,code,output,started,ended) VALUES(?,?,?,?,?,?,?,?)",
		j.At, j.User, j.Action, j.Status, j.Code, j.Output, j.Started, j.Ended)
	if err != nil {
		return 0, err
	}
	return r.LastInsertId()
}

func (s *Store) writeResult(j JobRow) error {
	_, err := s.DB.Exec("UPDATE jobs SET status=?, code=?, output=?, ended=? WHERE id=?", j.Status, j.Code, j.Output, j.Ended, j.ID)
	return err
}
