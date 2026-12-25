package system

import (
	"errors"
	"log"
	"net/http"
	"strconv"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Retention rules for the history. The audit log is kept for a long time (security trail); job output does not need to stay that long. A minimum always
// remains, so that the history is not empty on an install that is rarely used. How long audit and jobs are kept can be changed in the panel (settings
// retention.*), with a lower bound so that the security trail cannot be deleted suddenly. Network/hardware metrics stay at 7 days.
const (
	auditKeepDays = 365
	auditKeepMin  = 1000
	jobsKeepDays  = 90
	jobsKeepMin   = 200

	MinAuditDays = 90
	MinJobsDays  = 7
	MaxKeepDays  = 3650

	keyAuditDays = "retention.audit_days"
	keyJobsDays  = "retention.jobs_days"
)

// retentionDays reads the settings; a value that is missing, not a number or out of bounds falls back to the default (fail-safe, it does not delete more).
func retentionDays(st *store.Store) (audit, jobs int) {
	return clampDays(st.Setting(keyAuditDays, ""), auditKeepDays, MinAuditDays), clampDays(st.Setting(keyJobsDays, ""), jobsKeepDays, MinJobsDays)
}

func clampDays(raw string, def, min int) int {
	n, err := strconv.Atoi(raw)
	if err != nil || n < min || n > MaxKeepDays {
		return def
	}
	return n
}

func pruneHistory(st *store.Store, now time.Time) (audit, jobs int64) {
	day := int64(24 * 3600)
	ad, jd := retentionDays(st)
	if n, err := st.PruneAudit(now.Unix()-int64(ad)*day, auditKeepMin); err != nil {
		log.Printf("retensi audit gagal: %v", err)
	} else {
		audit = n
		if n > 0 {
			log.Printf("retensi audit: %d baris lama dibuang (jangkar rantai diperbarui)", n)
		}
	}
	if n, err := st.PruneJobs(now.Unix()-int64(jd)*day, jobsKeepMin); err != nil {
		log.Printf("retensi job gagal: %v", err)
	} else {
		jobs = n
		if n > 0 {
			log.Printf("retensi job: %d baris lama dibuang", n)
		}
	}
	return audit, jobs
}

type histTable struct {
	store.HistoryStat
	KeepDays int  `json:"keep_days"`
	MinDays  int  `json:"min_days"`
	KeepMin  int  `json:"keep_min"`
	Editable bool `json:"editable"`
}

type histInfo struct {
	DBBytes   int64       `json:"db_bytes"`
	WALBytes  int64       `json:"wal_bytes"`
	Tables    []histTable `json:"tables"`
	MaxDays   int         `json:"max_days"`
	AuditDays int         `json:"audit_days"`
	JobsDays  int         `json:"jobs_days"`
}

func histState(st *store.Store) histInfo {
	ad, jd := retentionDays(st)
	db, wal := st.DiskBytes()
	info := histInfo{DBBytes: db, WALBytes: wal, MaxDays: MaxKeepDays, AuditDays: ad, JobsDays: jd}
	for _, s := range st.HistoryStats() {
		t := histTable{HistoryStat: s, KeepDays: 7}
		switch s.Table {
		case "audit":
			t.KeepDays, t.MinDays, t.KeepMin, t.Editable = ad, MinAuditDays, auditKeepMin, true
		case "jobs":
			t.KeepDays, t.MinDays, t.KeepMin, t.Editable = jd, MinJobsDays, jobsKeepMin, true
		}
		info.Tables = append(info.Tables, t)
	}
	return info
}

// Storage: GET /api/history/storage. What the panel stores, since when, and for how long. Read-only.
func Storage(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	core.WriteJSON(w, 200, histState(a.Store))
}

// SetRetention: POST /api/history/retention. Changes how long audit and jobs are kept (the lower bound is enforced), optionally prunes right away. Shortening
// the time drops old history permanently, so it needs step-up and is recorded in the audit log.
func SetRetention(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		AuditDays *int `json:"audit_days"`
		JobsDays  *int `json:"jobs_days"`
		ApplyNow  bool `json:"apply_now"`
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if in.AuditDays == nil || in.JobsDays == nil {
		core.WriteError(w, 400, "audit_days dan jobs_days wajib diisi")
		return
	}
	if *in.AuditDays < MinAuditDays || *in.AuditDays > MaxKeepDays {
		core.WriteError(w, 400, "masa simpan audit harus "+strconv.Itoa(MinAuditDays)+" sampai "+strconv.Itoa(MaxKeepDays)+" hari")
		return
	}
	if *in.JobsDays < MinJobsDays || *in.JobsDays > MaxKeepDays {
		core.WriteError(w, 400, "masa simpan pekerjaan harus "+strconv.Itoa(MinJobsDays)+" sampai "+strconv.Itoa(MaxKeepDays)+" hari")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	oldA, oldJ := retentionDays(a.Store)
	if errors.Join(a.Store.SetSetting(keyAuditDays, strconv.Itoa(*in.AuditDays)), a.Store.SetSetting(keyJobsDays, strconv.Itoa(*in.JobsDays))) != nil {
		core.WriteError(w, 500, "gagal menyimpan")
		return
	}
	detail := "audit " + strconv.Itoa(oldA) + "->" + strconv.Itoa(*in.AuditDays) + " hari, job " + strconv.Itoa(oldJ) + "->" + strconv.Itoa(*in.JobsDays) + " hari"
	var pa, pj int64
	if in.ApplyNow {
		pa, pj = pruneHistory(a.Store, a.Now())
		detail += ", dipangkas sekarang: audit " + strconv.FormatInt(pa, 10) + ", job " + strconv.FormatInt(pj, 10)
	}
	a.Store.Audit(ss.User, "retention_set", detail, a.ClientIP(r), a.Now())
	st := histState(a.Store)
	core.WriteJSON(w, 200, map[string]any{"storage": st, "pruned": map[string]int64{"audit": pa, "jobs": pj}})
}

// PruneAuditBefore deletes audit log rows older than a date the admin picks (step-up). Pruning always starts at the oldest end, so the hash chain stays valid
// through the anchor; the newest rows are never deleted, and this action itself is recorded afterward as a new row in the chain.
func PruneAuditBefore(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Before int64 `json:"before"`
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	now := a.Now().Unix()
	if in.Before <= 0 || in.Before > now {
		core.WriteError(w, 400, "tanggal batas harus di masa lalu")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	n, err := a.Store.PruneAudit(in.Before, 1)
	if err != nil {
		core.WriteError(w, 500, "gagal memangkas log audit")
		return
	}
	if _, err := a.Store.VerifyAudit(); err != nil {
		core.WriteError(w, 500, "rantai audit tidak valid setelah pemangkasan: "+err.Error())
		return
	}
	a.Store.Audit(ss.User, "audit_prune", "sebelum "+time.Unix(in.Before, 0).Format("2006-01-02 15:04")+": "+strconv.FormatInt(n, 10)+" baris", a.ClientIP(r), a.Now())
	core.WriteJSON(w, 200, map[string]any{"deleted": n})
}
