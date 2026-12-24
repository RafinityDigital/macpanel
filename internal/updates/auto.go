package updates

import (
	"encoding/json"
	"errors"
	"io/fs"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Pembaruan otomatis. Yang memeriksa dan memasang adalah LaunchAgent milik lab (`lab update auto`), bukan panel; panel mengubah
// setelan, menampilkan keadaan, dan meneruskan hasil tiap jalan ke audit dan notifikasi (lihat overview/autoupdate.go).

// AutoItem: satu paket di hasil jalan terakhir. Reason/Why adalah kode tetap yang diterjemahkan UI.
type AutoItem struct {
	Name   string   `json:"name"`
	From   string   `json:"from"`
	To     string   `json:"to"`
	Reason string   `json:"reason,omitempty"`
	Why    string   `json:"why,omitempty"`
	Names  []string `json:"names,omitempty"`
}

// AutoRun: hasil satu jalan.
type AutoRun struct {
	ID        int64      `json:"id"`
	At        int64      `json:"at"`
	Ended     int64      `json:"ended"`
	Late      bool       `json:"late"`
	Mode      string     `json:"mode"`
	Result    string     `json:"result"`
	Why       string     `json:"why"`
	Installed []AutoItem `json:"installed"`
	Skipped   []AutoItem `json:"skipped"`
	Failed    *AutoItem  `json:"failed"`
	Errors    []string   `json:"errors"`
	Fresh     int        `json:"fresh"`
	Push      bool       `json:"push"`
}

// AutoHold: pemasangan ditahan setelah kegagalan sampai pemilik melanjutkannya.
type AutoHold struct {
	At   int64  `json:"at"`
	Name string `json:"name"`
}

// AutoStatus: keluaran `lab update auto status --json`, sudah disaring.
type AutoStatus struct {
	Enabled    bool      `json:"enabled"`
	Mode       string    `json:"mode"`
	Every      string    `json:"every"`
	Day        string    `json:"day"`
	Time       string    `json:"time"`
	Now        int64     `json:"now"`
	State      string    `json:"state"`
	Next       int64     `json:"next"`
	Missed     int64     `json:"missed"`
	Retry      int64     `json:"retry"`
	Waiting    []string  `json:"waiting"`
	WaitingWhy string    `json:"waiting_why"`
	Hold       *AutoHold `json:"hold"`
	Last       *AutoRun  `json:"last"`
	BackupOK   bool      `json:"backup_ok"`
	Log        string    `json:"log"`
}

var (
	autoTimeRE  = regexp.MustCompile(`^([01][0-9]|2[0-3]):[0-5][0-9]$`)
	autoModeOK  = map[string]bool{"install": true, "notify": true}
	autoEveryOK = map[string]bool{"daily": true, "weekly": true}
	autoDayOK   = map[string]bool{"sun": true, "mon": true, "tue": true, "wed": true, "thu": true, "fri": true, "sat": true}
	autoStateOK = map[string]bool{"off": true, "on": true, "running": true, "waiting_network": true, "postponed": true, "catching_up": true, "broken": true}
	autoResOK   = map[string]bool{"ok": true, "failed": true, "gave_up": true}
	autoWhyOK   = map[string]bool{"": true, "hold": true, "backup": true, "crash": true, "interrupted": true, "network": true, "busy": true, "services": true, "failed": true, "partial": true, "timeout": true}
	// autoReasonOK: kode alasan dari cli/labcli/autoupdate.py; yang asing tampil sebagai "unknown", tidak pernah sebagai aman.
	autoReasonOK = map[string]bool{
		"panel": true, "newver": true, "cask": true, "macos": true, "npm": true, "runtime": true, "unknown": true, "pinned": true, "database": true,
		"network": true, "security": true, "service": true, "major": true, "library": true, "blocked": true, "needs": true, "source": true, "pulls": true,
		"shared": true, "notify": true, "hold": true, "backup": true, "busy": true, "changed": true, "stopped": true,
	}
	autoNameRE = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9 @._+-]{0,59}$`)
)

// autoVerdict menyaring penilaian satu baris: hanya alat Homebrew biasa dengan alasan "safe" yang boleh tampil sebagai otomatis.
func autoVerdict(r UpdateRow) (bool, string, []string) {
	ok := r.Auto && r.AutoReason == "safe" && r.Kind == "tool" && r.Source == "homebrew" && !r.Pinned && !r.Major
	if ok {
		return true, "", names(r.AutoNames)
	}
	if !autoReasonOK[r.AutoReason] {
		return false, "unknown", nil
	}
	return false, r.AutoReason, names(r.AutoNames)
}

func autoItems(in []AutoItem) []AutoItem {
	out := []AutoItem{}
	for _, i := range in {
		if !autoNameRE.MatchString(i.Name) || (i.From != "" && !verRE.MatchString(i.From)) || (i.To != "" && !verRE.MatchString(i.To)) || len(out) >= 300 {
			continue
		}
		if i.Reason != "" && !autoReasonOK[i.Reason] {
			i.Reason = "unknown"
		}
		if !autoWhyOK[i.Why] {
			i.Why = "failed"
		}
		i.Names = names(i.Names)
		out = append(out, i)
	}
	return out
}

func cleanRun(r *AutoRun) *AutoRun {
	if r == nil || r.ID < 1 || !autoResOK[r.Result] {
		return nil
	}
	if !autoWhyOK[r.Why] {
		r.Why = ""
	}
	if !autoModeOK[r.Mode] {
		r.Mode = ""
	}
	r.Installed, r.Skipped = autoItems(r.Installed), autoItems(r.Skipped)
	if r.Failed != nil {
		if f := autoItems([]AutoItem{*r.Failed}); len(f) == 1 {
			r.Failed = &f[0]
		} else {
			r.Failed = nil
		}
	}
	errs := []string{}
	for _, e := range r.Errors {
		if len(e) <= 60 && len(errs) < 10 {
			errs = append(errs, e)
		}
	}
	r.Errors = errs
	return r
}

func cleanHold(h *AutoHold) *AutoHold {
	if h != nil && h.Name != "" && !autoNameRE.MatchString(h.Name) {
		h.Name = ""
	}
	return h
}

// ParseAuto membaca keluaran `lab update auto status --json`. Setelan di luar daftar = galat, bukan tebakan.
func ParseAuto(out string) (AutoStatus, error) {
	var s AutoStatus
	if err := json.Unmarshal([]byte(out), &s); err != nil {
		return AutoStatus{}, err
	}
	if !autoModeOK[s.Mode] || !autoEveryOK[s.Every] || !autoDayOK[s.Day] || !autoTimeRE.MatchString(s.Time) || !autoStateOK[s.State] {
		return AutoStatus{}, errors.New("jadwal tidak valid")
	}
	w := []string{}
	for _, n := range s.Waiting {
		if n = store.Clean(n, 60); n != "" && len(w) < 5 {
			w = append(w, n)
		}
	}
	s.Waiting = w
	if !autoWhyOK[s.WaitingWhy] {
		s.WaitingWhy = ""
	}
	s.Last, s.Hold, s.Log = cleanRun(s.Last), cleanHold(s.Hold), store.Clean(s.Log, 120)
	return s, nil
}

// ReadAutoState membaca hasil jalan terakhir langsung dari berkas status lab (tanpa menjalankan proses; dipanggil tiap menit).
// Berkas tidak ada = fitur belum pernah dipakai.
func ReadAutoState(home string) (*AutoRun, *AutoHold) {
	b, err := os.ReadFile(filepath.Join(home, ".config/macminiops/auto-update-state.json"))
	if errors.Is(err, fs.ErrNotExist) || err != nil || len(b) > 1<<20 {
		return nil, nil
	}
	var raw struct {
		Last *AutoRun  `json:"last"`
		Hold *AutoHold `json:"hold"`
	}
	if json.Unmarshal(b, &raw) != nil {
		return nil, nil
	}
	return cleanRun(raw.Last), cleanHold(raw.Hold)
}

func autoReply(a *core.App, w http.ResponseWriter, args []string, timeout time.Duration) bool {
	res := a.RunLabTimeout(args, "", timeout)
	if res.Code != 0 {
		core.WriteError(w, 422, labError(res, "gagal membaca pembaruan otomatis"))
		return false
	}
	s, err := ParseAuto(jsonPart(res.Out))
	if err != nil {
		core.WriteError(w, 502, "gagal membaca pembaruan otomatis")
		return false
	}
	core.WriteJSON(w, 200, s)
	return true
}

// AutoGet: setelan dan keadaan pembaruan otomatis (hanya baca).
func AutoGet(a *core.App, w http.ResponseWriter, _ *http.Request, _ *store.Session) {
	autoReply(a, w, []string{"update", "auto", "status", "--json"}, a.Timeout)
}

// AutoSet: nyalakan, matikan, atau ubah mode dan jadwal. Semua nilai wajib dikirim dan divalidasi di sini, lalu diulang oleh lab.
// Langsung dijalankan (bukan job): tidak menunggu antrean pembaruan yang bisa berjalan setengah jam.
func AutoSet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Enabled *bool  `json:"enabled"`
		Mode    string `json:"mode"`
		Every   string `json:"every"`
		Day     string `json:"day"`
		Time    string `json:"time"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Enabled == nil || !autoModeOK[in.Mode] || !autoEveryOK[in.Every] || !autoDayOK[in.Day] || !autoTimeRE.MatchString(in.Time) {
		core.WriteError(w, 400, "jadwal tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	act := "off"
	if *in.Enabled {
		act = "on"
	}
	args := []string{"update", "auto", act, "--mode", in.Mode, "--every", in.Every, "--day", in.Day, "--time", in.Time, "--json"}
	ok := autoReply(a, w, args, a.Timeout)
	detail := strings.Join([]string{act, in.Mode, in.Every, in.Day, in.Time}, " ")
	a.Store.Audit(ss.User, "update_auto", detail+" -> "+map[bool]string{true: "ok", false: "gagal"}[ok], a.ClientIP(r), a.Now())
}

// AutoAck: pemilik sudah melihat kegagalan; pemasangan otomatis boleh lagi mulai jadwal berikutnya.
func AutoAck(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	if autoReply(a, w, []string{"update", "auto", "ack", "--json"}, a.Timeout) {
		a.Store.Audit(ss.User, "update_auto_ack", "", a.ClientIP(r), a.Now())
	}
}

// AuditDetail: ringkasan satu jalan untuk log audit.
func (r *AutoRun) AuditDetail() string {
	d := "#" + strconv.FormatInt(r.ID, 10) + " dipasang " + strconv.Itoa(len(r.Installed)) + ", dilewati " + strconv.Itoa(len(r.Skipped))
	for _, i := range r.Installed {
		d += "; " + i.Name + " " + i.From + " -> " + i.To
	}
	if r.Failed != nil {
		d += "; gagal: " + r.Failed.Name
	}
	return d + " -> " + r.Result
}
