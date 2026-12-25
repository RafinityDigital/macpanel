package updates

import (
	"encoding/json"
	"net/http"
	"regexp"
	"strings"
	"sync"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// UpdateRow: satu pembaruan tersedia. Kind memisahkan tab di panel (runtime, service, app, tool, lib, panel).
type UpdateRow struct {
	Kind       string `json:"kind"`
	Source     string `json:"source"`
	Name       string `json:"name"`
	From       string `json:"from"`
	To         string `json:"to"`
	Pinned     bool   `json:"pinned"`
	Major      bool   `json:"major"`
	Upgradable bool   `json:"upgradable"`
	Target     string `json:"target"`
	Note       string `json:"note"`
	Behind     int    `json:"behind,omitempty"`
	// UsedBy: formula terpasang yang memakai paket ini langsung (ditampilkan "dipakai oleh").
	UsedBy []string `json:"used_by,omitempty"`
	// PinnedDependents: formula ter-pin yang me-link pustaka ini; WithPinned ikut di-upgrade (unpin -> upgrade -> pin);
	// BlockedBy membuat pustaka dilewati (belum ada versi yang dibangun ulang).
	PinnedDependents []string `json:"pinned_dependents,omitempty"`
	WithPinned       []string `json:"with_pinned,omitempty"`
	BlockedBy        []string `json:"blocked_by,omitempty"`
	// Skip: alasan pustaka dilewati dari "perbarui semua" (major, pinned, blocked).
	Skip string `json:"skip,omitempty"`
	// BlockedLibs + BlockedBy: upgrade baris ini ikut menaikkan pustaka yang ditahan pin, jadi tidak ditawarkan. Needs: paket yang
	// harus diperbarui dulu.
	BlockedLibs []string `json:"blocked_libs,omitempty"`
	Needs       []string `json:"needs,omitempty"`
	// Auto: akan dipasang pembaruan otomatis; AutoReason + AutoNames: alasannya bila tidak.
	Auto       bool     `json:"auto"`
	AutoReason string   `json:"auto_reason,omitempty"`
	AutoNames  []string `json:"auto_names,omitempty"`
	// Homepage: tautan catatan rilis (hanya http/https). ActionPage: halaman panel untuk versi mayor (runtime, database, aplikasi).
	Homepage   string `json:"homepage,omitempty"`
	ActionPage string `json:"action_page,omitempty"`
}

// Check: hasil `lab update check --json`, sudah disaring.
type Check struct {
	Items  []UpdateRow
	Pins   []string
	Errors []string
	Panel  string // MacPanel version that was compared with the latest one, "" when that was not possible
}

var (
	kindOK     = map[string]bool{"runtime": true, "service": true, "app": true, "tool": true, "lib": true, "panel": true, "newver": true}
	sourceOK   = map[string]bool{"homebrew": true, "mise": true, "npm": true, "git": true}
	targetRE   = regexp.MustCompile(`^(newver:mise:[a-z]{1,20}@[0-9]+(\.[0-9]+){0,2}|newver:php:[0-9]\.[0-9]{1,2}|mise:[a-z]{1,20}|npm:[a-z0-9][a-z0-9._-]{0,59}|panel|[a-z0-9][a-z0-9@._+-]{0,59})$`)
	newverMise = regexp.MustCompile(`^newver:mise:([a-z]{1,20})@[0-9]+(\.[0-9]+){0,2}$`)
	newverPHP  = regexp.MustCompile(`^newver:php:([0-9]\.[0-9]{1,2})$`)
	npmRE      = regexp.MustCompile(`^[a-z0-9][a-z0-9._-]{0,59}$`)
	verRE      = regexp.MustCompile(`^[A-Za-z0-9._+~-]{1,40}$`)
	// homeRE: hanya http(s) dengan host dan path sederhana; UI menampilkannya sebagai tautan, jadi skema lain (javascript:) dibuang.
	homeRE  = regexp.MustCompile(`^https?://[A-Za-z0-9.-]{1,100}(/[A-Za-z0-9._~%/+:@!$&'()*,;=?#-]{0,200})?$`)
	skipOK  = map[string]bool{"": true, "major": true, "pinned": true, "blocked": true, "needs": true}
	pageOK  = map[string]bool{"": true, "runtime": true, "database": true, "aplikasi": true}
	maxList = 20
)

// names menyaring daftar nama formula: yang bentuknya tidak sah dibuang, maksimal maxList.
func names(in []string) []string {
	var out []string
	for _, n := range in {
		if formulaRE.MatchString(n) && len(out) < maxList {
			out = append(out, n)
		}
	}
	return out
}

// ParseCheck membaca keluaran `lab update check --json`. Baris yang bentuknya tidak dikenal dibuang, bukan dipercaya:
// panel meneruskan Target ke `lab update apply`, jadi hanya bentuk yang sah yang boleh lewat.
func ParseCheck(out string) (Check, error) {
	var raw struct {
		Items  []UpdateRow `json:"items"`
		Pins   []string    `json:"pins"`
		Errors []string    `json:"errors"`
		Panel  string      `json:"panel"`
	}
	if err := json.Unmarshal([]byte(out), &raw); err != nil {
		return Check{}, err
	}
	c := Check{Items: []UpdateRow{}, Pins: []string{}, Errors: []string{}}
	for _, r := range raw.Items {
		if !kindOK[r.Kind] || !sourceOK[r.Source] || !targetRE.MatchString(r.Target) || !verRE.MatchString(r.From) || !verRE.MatchString(r.To) || r.Name == "" || len(r.Name) > 60 {
			continue
		}
		if len(r.Note) > 12 {
			r.Note = ""
		}
		r.UsedBy, r.PinnedDependents, r.WithPinned, r.BlockedBy = names(r.UsedBy), names(r.PinnedDependents), names(r.WithPinned), names(r.BlockedBy)
		r.BlockedLibs, r.Needs = names(r.BlockedLibs), names(r.Needs)
		r.Auto, r.AutoReason, r.AutoNames = autoVerdict(r)
		if !skipOK[r.Skip] {
			r.Skip = "blocked"
		}
		if !homeRE.MatchString(r.Homepage) {
			r.Homepage = ""
		}
		if !pageOK[r.ActionPage] {
			r.ActionPage = ""
		}
		c.Items = append(c.Items, r)
	}
	for _, p := range raw.Pins {
		if formulaRE.MatchString(p) {
			c.Pins = append(c.Pins, p)
		}
	}
	for _, e := range raw.Errors {
		if len(e) <= 60 {
			c.Errors = append(c.Errors, e)
		}
	}
	if verRE.MatchString(raw.Panel) {
		c.Panel = raw.Panel
	}
	return c, nil
}

var formulaRE = regexp.MustCompile(`^[a-z0-9][a-z0-9@._+-]{0,59}$`)

// CheckTTL: hasil cek pembaruan dipakai ulang selama ini. Cek butuh jaringan (brew, npm) dan beberapa detik,
// padahal daftar pembaruan jarang berubah dalam hitungan menit. ?fresh=1 (tombol Cek sekarang) selalu memeriksa ulang.
const CheckTTL = 30 * time.Minute

// failedCheckTTL: hasil yang sebagian sumbernya gagal dibaca hanya dipakai ulang sebentar.
const failedCheckTTL = 2 * time.Minute

type checkCache struct {
	mu   sync.Mutex
	body map[string]any
	at   time.Time
	gen  int // naik tiap ForgetCheck; bacaan yang dimulai sebelum itu tidak boleh disimpan
}

// put menyimpan hasil bacaan yang dimulai pada generasi gen; dibuang bila paket berubah selagi membaca.
func (c *checkCache) put(gen int, body map[string]any, at time.Time) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.gen == gen {
		c.body, c.at = body, at
	}
}

// ForgetCheck membuang hasil tersimpan (dipanggil saat pembaruan/pin dijalankan).
func ForgetCheck(a *core.App) {
	for _, k := range []string{"updates-check", "updates-inventory"} {
		c := core.Local[checkCache](a, k)
		c.mu.Lock()
		c.body = nil
		c.gen++
		c.mu.Unlock()
	}
}

func UpdatesCheck(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	cc := core.Local[checkCache](a, "updates-check")
	fresh := r.URL.Query().Get("fresh") == "1"
	cc.mu.Lock()
	if !fresh && cc.body != nil && a.Now().Sub(cc.at) < CheckTTL {
		body := cc.body
		cc.mu.Unlock()
		core.WriteJSON(w, 200, body)
		return
	}
	gen := cc.gen
	cc.mu.Unlock()
	res := a.RunLabTimeout([]string{"update", "check", "--json"}, "", a.Timeout)
	if res.Code != 0 {
		core.WriteError(w, 502, "gagal memeriksa pembaruan")
		return
	}
	c, err := ParseCheck(res.Out)
	if err != nil {
		core.WriteError(w, 502, "keluaran lab update check bukan JSON")
		return
	}
	body := map[string]any{"updates": c.Items, "pins": c.Pins, "errors": c.Errors, "panel": c.Panel, "checked": a.Now().Unix()}
	at := a.Now()
	if len(c.Errors) > 0 { // sebagian sumber gagal (jaringan putus sebentar): jangan ditampilkan setengah jam
		at = at.Add(failedCheckTTL - CheckTTL)
	}
	cc.put(gen, body, at)
	core.WriteJSON(w, 200, body)
}

// validTarget memeriksa target pembaruan (bentuk yang sama dengan lab). Pesan galat untuk klien, "" bila sah.
func validTarget(t string) string {
	switch {
	case t == "panel":
		return "MacPanel diperbarui lewat Terminal: git pull --ff-only, lalu ./install.sh --yes"
	case t == "lib:all":
	case strings.HasPrefix(t, "newver:"):
		if m := newverMise.FindStringSubmatch(t); m != nil {
			if !core.RuntimeTools[m[1]] {
				return "tool mise tidak dikenal"
			}
		} else if m := newverPHP.FindStringSubmatch(t); m == nil || !core.ValidPHP(m[1]) {
			return "target versi baru tidak valid"
		}
	case strings.HasPrefix(t, "npm:"):
		if !npmRE.MatchString(strings.TrimPrefix(t, "npm:")) {
			return "nama aplikasi npm tidak valid"
		}
	case strings.HasPrefix(t, "mise:"):
		if !core.RuntimeTools[strings.TrimPrefix(t, "mise:")] {
			return "tool mise tidak dikenal"
		}
	case !formulaRE.MatchString(t):
		return "nama formula tidak valid"
	}
	return ""
}

// majorAllowed: allow_major hanya untuk aplikasi npm (rollback data) dan formula tunggal. lab membatasi lagi ke alat CLI
// dan pustaka dependensi yang dilewati semata karena versi mayor (tidak di-pin, tidak diblokir dependent ter-pin).
func majorAllowed(t string) bool {
	return strings.HasPrefix(t, "npm:") || (formulaRE.MatchString(t) && !strings.Contains(t, ":"))
}

type applyGuard struct{ mu sync.Mutex }

func UpdatesApply(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Target, Confirm string
		AllowPinned     bool `json:"allow_pinned"`
		// AllowMajor: aplikasi npm (CLI mencadangkan data dan rollback), alat CLI Homebrew, atau pustaka yang
		// dilewati karena versi mayor (CLI menolak jenis lain).
		AllowMajor bool `json:"allow_major"`
		// NoBackup: persetujuan tegas untuk berjalan tanpa backup saat disk backup tidak terpasang. lab tetap menolak bila
		// rencananya menyentuh database.
		NoBackup bool `json:"no_backup"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	t := in.Target
	if msg := validTarget(t); msg != "" {
		core.WriteError(w, 400, msg)
		return
	}
	if in.AllowMajor && !majorAllowed(t) {
		core.WriteError(w, 400, "upgrade versi mayor hanya untuk aplikasi npm, alat CLI, dan pustaka yang dilewati karena versi mayor")
		return
	}
	if in.NoBackup && (strings.HasPrefix(t, "npm:") || strings.HasPrefix(t, "mise:") || strings.HasPrefix(t, "newver:mise:")) {
		core.WriteError(w, 400, "persetujuan tanpa backup hanya untuk paket Homebrew")
		return
	}
	if in.Confirm != t {
		core.WriteError(w, 400, "ketik ulang nama target untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"update", "apply", t}
	if in.NoBackup {
		args = append(args, "--no-backup")
	}
	if in.AllowPinned {
		args = append(args, "--allow-pinned")
	}
	if in.AllowMajor {
		args = append(args, "--allow-major")
	}
	// Dua klik (atau dua tab) tidak boleh mengantrekan target yang sama: cek dan pendaftaran job di bawah satu kunci.
	g := core.Local[applyGuard](a, "updates-apply")
	g.mu.Lock()
	defer g.mu.Unlock()
	for _, j := range a.Store.ActiveJobs() {
		if j.Action == "update_apply "+t {
			core.WriteError(w, 409, "pembaruan "+t+" sudah antre atau sedang berjalan")
			return
		}
	}
	ForgetCheck(a)
	core.RespondAsync(w, a.StartAsyncThen(ss, a.ClientIP(r), "update_apply", t, args, "", func() { ForgetCheck(a) }))
}

// PlanRow: satu paket dalam rencana.
type PlanRow struct {
	Name string `json:"name"`
	From string `json:"from"`
	To   string `json:"to"`
}

// SkipRow: pustaka yang dilewati beserta alasannya.
type SkipRow struct {
	Name      string   `json:"name"`
	Reason    string   `json:"reason"`
	BlockedBy []string `json:"blocked_by"`
	UsedBy    []string `json:"used_by"`
	// BlockedLibs: pustaka tertahan yang ikut naik; Needs: paket yang harus diperbarui dulu.
	BlockedLibs []string `json:"blocked_libs,omitempty"`
	Needs       []string `json:"needs,omitempty"`
}

// PlanBackup: bisakah backup dibuat sebelum pembaruan ini. Loc = nama disk backup ("" = disk internal).
type PlanBackup struct {
	OK   bool   `json:"ok"`
	Loc  string `json:"loc"`
	Last int64  `json:"last"`
}

// Plan: hasil `lab update plan <target> --json`, sudah disaring.
type Plan struct {
	Target     string    `json:"target"`
	Requested  []PlanRow `json:"requested"`
	Dependents []PlanRow `json:"dependents"`
	Pinned     []PlanRow `json:"pinned"`
	Restart    []string  `json:"restart"`
	Skipped    []SkipRow `json:"skipped"`
	Notes      []string  `json:"notes"`
	// Databases: database yang disentuh rencana (tanpa backup ditolak). Backup nil = alur ini tidak memakai backup penuh.
	Databases []string    `json:"databases"`
	Backup    *PlanBackup `json:"backup,omitempty"`
}

var noteRE = regexp.MustCompile(`^[a-z-]{1,24}(:[a-z0-9@._+,-]{1,200})?$`)

func planRows(in []PlanRow) []PlanRow {
	out := []PlanRow{}
	for _, r := range in {
		if formulaRE.MatchString(r.Name) && (r.From == "" || verRE.MatchString(r.From)) && (r.To == "" || verRE.MatchString(r.To)) && len(out) < 200 {
			out = append(out, r)
		}
	}
	return out
}

// ParsePlan membaca keluaran `lab update plan --json`. Nama dan versi yang bentuknya tidak dikenal dibuang.
func ParsePlan(out string) (Plan, error) {
	var raw Plan
	if err := json.Unmarshal([]byte(out), &raw); err != nil {
		return Plan{}, err
	}
	p := Plan{Target: raw.Target, Requested: planRows(raw.Requested), Dependents: planRows(raw.Dependents), Pinned: planRows(raw.Pinned), Restart: []string{}, Skipped: []SkipRow{}, Notes: []string{}, Databases: append([]string{}, names(raw.Databases)...)}
	if raw.Backup != nil {
		p.Backup = &PlanBackup{OK: raw.Backup.OK, Loc: store.Clean(raw.Backup.Loc, 80), Last: raw.Backup.Last}
	}
	for _, n := range raw.Restart {
		if formulaRE.MatchString(n) {
			p.Restart = append(p.Restart, n)
		}
	}
	for _, s := range raw.Skipped {
		if formulaRE.MatchString(s.Name) && skipOK[s.Reason] && s.Reason != "" {
			p.Skipped = append(p.Skipped, SkipRow{Name: s.Name, Reason: s.Reason, BlockedBy: append([]string{}, names(s.BlockedBy)...), UsedBy: append([]string{}, names(s.UsedBy)...), BlockedLibs: names(s.BlockedLibs), Needs: names(s.Needs)})
		}
	}
	for _, n := range raw.Notes {
		if noteRE.MatchString(n) {
			p.Notes = append(p.Notes, n)
		}
	}
	return p, nil
}

// UpdatesPlan: rencana lengkap sebelum konfirmasi (hanya baca): yang diminta, dependent yang ikut diperbarui Homebrew,
// pin yang dilepas sementara, pustaka yang dilewati, dan layanan yang akan di-restart.
func UpdatesPlan(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	t := r.URL.Query().Get("target")
	if msg := validTarget(t); msg != "" {
		core.WriteError(w, 400, msg)
		return
	}
	res := a.RunLabTimeout([]string{"update", "plan", t, "--json"}, "", a.Timeout)
	if res.Code != 0 {
		core.WriteError(w, 422, labError(res, "gagal menyusun rencana"))
		return
	}
	p, err := ParsePlan(res.Out)
	if err != nil {
		core.WriteError(w, 502, "keluaran lab update plan bukan JSON")
		return
	}
	p.Target = t
	core.WriteJSON(w, 200, p)
}

// InvRow: satu paket Homebrew terpasang (tab Sistem > Paket).
type InvRow struct {
	Name      string   `json:"name"`
	Version   string   `json:"version"`
	Kind      string   `json:"kind"`
	Service   bool     `json:"service"`
	Cask      bool     `json:"cask"`
	Pinned    bool     `json:"pinned"`
	OnRequest bool     `json:"on_request"`
	UsedBy    []string `json:"used_by"`
	UsedByN   int      `json:"used_by_count"`
	Outdated  bool     `json:"outdated"`
	Latest    string   `json:"latest"`
	Desc      string   `json:"desc"`
	Homepage  string   `json:"homepage,omitempty"`
	// Kolom aksi (lab pkg): Removable = tombol Hapus; Block = alasan terkunci; ProtectedReason = dipakai MacPanel (gembok);
	// AppID = id katalog halaman Aplikasi (tautan Kelola). Lab mengulang semua cek saat eksekusi.
	Removable       bool   `json:"removable"`
	Block           string `json:"block,omitempty"`
	ProtectedReason string `json:"protected_reason,omitempty"`
	AppID           string `json:"app_id,omitempty"`
}

var invKindOK = map[string]bool{"app": true, "runtime": true, "tool": true, "lib": true}

// ParseInventory membaca keluaran `lab update inventory --json`; baris dengan nama/versi/jenis tidak sah dibuang.
func ParseInventory(out string) ([]InvRow, error) {
	var raw struct {
		Items []InvRow `json:"items"`
	}
	if err := json.Unmarshal([]byte(out), &raw); err != nil {
		return nil, err
	}
	rows := []InvRow{}
	for _, r := range raw.Items {
		if !formulaRE.MatchString(r.Name) || !invKindOK[r.Kind] || (r.Version != "" && !verRE.MatchString(r.Version)) {
			continue
		}
		if r.Latest != "" && !verRE.MatchString(r.Latest) {
			r.Latest = ""
		}
		if !homeRE.MatchString(r.Homepage) {
			r.Homepage = ""
		}
		if len(r.Desc) > 160 {
			r.Desc = r.Desc[:160]
		}
		r.UsedBy = append([]string{}, names(r.UsedBy)...)
		sanitizeInv(&r)
		rows = append(rows, r)
	}
	return rows, nil
}

// ParseInventoryOrphans: nama pustaka yang akan dihapus brew autoremove (kunci "autoremove" keluaran inventory), maks 200.
func ParseInventoryOrphans(out string) []string {
	var raw struct {
		Autoremove []string `json:"autoremove"`
	}
	res := []string{}
	if json.Unmarshal([]byte(out), &raw) != nil {
		return res
	}
	for _, n := range raw.Autoremove {
		if fullNameRE.MatchString(n) && len(res) < 200 {
			res = append(res, n)
		}
	}
	return res
}

// UpdatesInventory: semua paket Homebrew terpasang (hanya baca), disimpan CheckTTL seperti cek pembaruan; ?fresh=1 membaca ulang.
func UpdatesInventory(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	cc := core.Local[checkCache](a, "updates-inventory")
	fresh := r.URL.Query().Get("fresh") == "1"
	cc.mu.Lock()
	if !fresh && cc.body != nil && a.Now().Sub(cc.at) < CheckTTL {
		body := cc.body
		cc.mu.Unlock()
		core.WriteJSON(w, 200, body)
		return
	}
	gen := cc.gen
	cc.mu.Unlock()
	res := a.RunLabTimeout([]string{"update", "inventory", "--json"}, "", a.Timeout)
	if res.Code != 0 {
		core.WriteError(w, 502, "gagal membaca paket terpasang")
		return
	}
	rows, err := ParseInventory(res.Out)
	if err != nil {
		core.WriteError(w, 502, "keluaran lab update inventory bukan JSON")
		return
	}
	body := map[string]any{"items": rows, "checked": a.Now().Unix(), "autoremove": ParseInventoryOrphans(res.Out)}
	cc.put(gen, body, a.Now())
	core.WriteJSON(w, 200, body)
}

// UpdatesPin: pin atau lepas pin sebuah formula Homebrew (tidak ikut brew upgrade). Untuk alat yang hanya punya satu versi
// (mis. composer) supaya seri mayor baru tidak ikut naik.
func UpdatesPin(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	var in struct {
		Name string `json:"name"`
		Pin  bool   `json:"pin"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !formulaRE.MatchString(in.Name) {
		core.WriteError(w, 400, "nama formula tidak valid")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"update", "pin", in.Name}
	if !in.Pin {
		args = append(args, "--off")
	}
	ForgetCheck(a)
	core.RespondAsync(w, a.StartAsyncThen(ss, a.ClientIP(r), "update_pin", in.Name, args, "", func() { ForgetCheck(a) }))
}
