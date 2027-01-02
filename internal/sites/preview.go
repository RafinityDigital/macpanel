package sites

import (
	"crypto/sha256"
	"encoding/hex"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"sync"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// Test copies: one Git branch of a site at an address of its own (core/preview.go has the record). `macpanel preview` does the work and closes a copy off from
// the internet; the panel adds who may do it, the password, and the Activity record.

const (
	previewRead  = 30 * time.Second
	previewCheck = 90 * time.Second // measures the database and the uploaded files
	previewGit   = 60 * time.Second // asks the Git server
)

var (
	stepRE  = regexp.MustCompile(`^[a-z_]{3,40}$`)
	blankRE = regexp.MustCompile(`^[A-Z][A-Z0-9_]{1,80}$`) // the names that envKeyRE takes
	hashRE  = regexp.MustCompile(`^[0-9a-f]{4,64}$`)

	copyStates = map[string]bool{"creating": true, "ok": true, "updating": true, "failed": true, "stuck": true, "removing": true}
	checkWhy   = map[string]bool{"": true, "not_git": true, "many_db": true, "remote_db": true, "limit_site": true, "limit_mac": true, "disk": true, "system": true, "is_copy": true, "apache": true}
	netFor     = map[string]bool{"1h": true, "8h": true, "always": true, "off": true}
)

// branchOK: what `git check-ref-format --branch` takes, without what can be read as an option of a command or cannot be seen. Wider than the rule for the webhook
// (branchRE in internal/deploy): the branch comes from the repository, not from a keyboard.
func branchOK(b string) bool {
	if b == "" || b == "@" || len(b) > 200 || !utf8.ValidString(b) || strings.ContainsAny(b, " ~^:?*[\\") || strings.Contains(b, "..") || strings.Contains(b, "@{") || strings.HasPrefix(b, "-") || strings.HasSuffix(b, ".") {
		return false
	}
	if strings.ContainsFunc(b, func(r rune) bool { return unicode.IsControl(r) || unicode.Is(unicode.Cf, r) || unicode.IsSpace(r) }) {
		return false
	}
	return !slices.ContainsFunc(strings.Split(b, "/"), func(p string) bool {
		return p == "" || strings.HasPrefix(p, ".") || strings.HasSuffix(p, ".lock")
	})
}

const maxCopyName = 30 // the same as newSiteRE

var notSlugRE = regexp.MustCompile(`[^a-z0-9]+`)

// copyAddress: the name that `macpanel preview create` gives a copy, to show it before there is one. lab decides, and also looks at the databases.
func copyAddress(site, branch string, taken func(string) bool) string {
	slug := strings.Trim(notSlugRE.ReplaceAllString(strings.ToLower(branch), "-"), "-")
	if n := site + "-" + slug; slug != "" && len(n) <= maxCopyName && !taken(n) {
		return n
	}
	sum := sha256.Sum256([]byte(site + "\x00" + branch))
	head := strings.Trim(site[:min(len(site), 14)], "-")
	for _, size := range []int{4, 6, 8} {
		parts := []string{head, strings.Trim(slug[:min(len(slug), maxCopyName-len(head)-size-2)], "-"), hex.EncodeToString(sum[:])[:size]}
		if n := strings.Join(slices.DeleteFunc(parts, func(p string) bool { return p == "" }), "-"); !taken(n) {
			return n
		}
	}
	return ""
}

// nameTaken: there is a site, a folder or a copy with this name, or the system uses it.
func nameTaken(a *core.App, all core.Copies) func(string) bool {
	return func(n string) bool {
		if _, copied := all.By[n]; copied || !newNameOK(n) {
			return true
		}
		conf, _ := a.SiteConf(n)
		_, site := os.Stat(conf)
		_, dir := os.Lstat(filepath.Join(a.Wwwroot, n))
		return site == nil || dir == nil
	}
}

// PreviewCopy is a copy as `macpanel preview list --json` gives it.
type PreviewCopy struct {
	Name     string   `json:"name"`
	Parent   string   `json:"parent"`
	Branch   string   `json:"branch"`
	Kind     string   `json:"kind"`
	State    string   `json:"state"`
	Commit   string   `json:"commit"`
	Subject  string   `json:"subject"`
	Created  int64    `json:"created"`
	Updated  int64    `json:"updated"`
	Pushed   int64    `json:"pushed"`
	Opened   int64    `json:"opened"`
	Kept     int64    `json:"kept"`
	Data     string   `json:"data"`
	Uploads  bool     `json:"uploads"`
	Size     int64    `json:"size"`
	NetUntil int64    `json:"net_until"` // 0 = closed, -1 = until it is closed
	Public   bool     `json:"public"`
	Gone     bool     `json:"gone"`
	Old      bool     `json:"old"`
	Blank    []string `json:"blank"` // names only
	Error    string   `json:"error"`
}

// copyRow adds what the panel knows about it.
type copyRow struct {
	PreviewCopy
	Job    int64  `json:"job"`     // the last thing that was done to it, 0 = nothing that this account may see
	JobNow string `json:"job_now"` // its status
}

type previewLimits struct {
	Site       int `json:"site"`
	Mac        int `json:"mac"`
	FreeGB     int `json:"free_gb"`
	RemindDays int `json:"remind_days"`
}

type previewList struct {
	Limits previewLimits `json:"limits"`
	Sites  map[string]struct {
		Auto  *bool    `json:"auto"`
		Steps []string `json:"steps"`
	} `json:"sites"`
	Copies []PreviewCopy `json:"copies"`
}

// clean limits what lab reported once more, like PublicDomain.Clean: the subject of a commit and an error are the words of somebody else.
func (c *PreviewCopy) clean() {
	if !copyStates[c.State] {
		c.State = "stuck"
	}
	if c.Data != "empty" {
		c.Data = "copy"
	}
	if !hashRE.MatchString(c.Commit) {
		c.Commit = ""
	}
	c.Branch, c.Subject, c.Error = store.Clean(c.Branch, 200), store.Clean(c.Subject, 120), store.Clean(core.Scrub(c.Error), 600)
	c.Blank = slices.DeleteFunc(c.Blank, func(k string) bool { return !blankRE.MatchString(k) })
	if c.Blank == nil {
		c.Blank = []string{}
	}
	c.Size, c.NetUntil = max(c.Size, 0), max(c.NetUntil, -1)
}

// parentParam: the site in the path, which has to be one that can have copies: not a copy itself.
func parentParam(a *core.App, w http.ResponseWriter, r *http.Request) (string, bool) {
	name, ok := a.SiteParam(w, r, true)
	return name, ok && a.NotForCopy(w, name)
}

// labWhy: the reason that lab gave, "" when there is none that can be shown.
func labWhy(reason string) string {
	why, _ := core.CutName(reason)
	if why = store.Clean(why, 600); len(why) > 300 {
		return ""
	}
	return why
}

// Previews: GET /api/sites/{name}/previews. The copies of a site, its settings for them, and what its webhook does.
func Previews(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := a.SiteRead(w, r, true)
	if !ok || !a.NotForCopy(w, name) {
		return
	}
	var l core.Lenient[previewList]
	if why, ok := a.LabData([]string{"preview", "list", name, "--json"}, previewRead, &l); !ok {
		msg := labWhy(why)
		if msg == "" {
			msg = "gagal membaca salinan uji"
		}
		core.WriteError(w, 502, msg)
		return
	}
	all, _ := a.Copies()
	rows := []copyRow{}
	for _, c := range l.V.Copies {
		if c.Parent != name || !core.SiteRE.MatchString(c.Name) {
			continue
		}
		c.clean()
		c.Gone = c.Gone || a.CopyGone(c.Name)
		x := copyRow{PreviewCopy: c}
		if j := a.Store.LastJob(core.CopyPush+" "+c.Name+" ", "preview_update "+c.Name, "preview_refill "+c.Name, "preview_remove "+c.Name, "preview_create "+createDetail(name, c.Branch)); j != nil && core.SeesJob(ss, j) {
			x.Job, x.JobNow = j.ID, j.Status
		}
		rows = append(rows, x)
	}
	slices.SortStableFunc(rows, func(x, y copyRow) int { return int(y.Created - x.Created) })
	steps := l.V.Sites[name].Steps
	if steps == nil {
		steps = []string{}
	}
	h := a.Store.GetHook(name)
	core.WriteJSON(w, 200, map[string]any{"limits": l.V.Limits, "auto": all.Auto(name), "steps": steps, "copies": rows, "mac": len(all.By),
		"hook": h != nil, "other_repo": a.OtherRepo(name)})
}

// PreviewsCheck: GET /api/sites/{name}/previews/check. Can this site have one more copy, and what would be copied.
func PreviewsCheck(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := parentParam(a, w, r)
	if !ok {
		return
	}
	var l core.Lenient[struct {
		OK   bool   `json:"ok"`
		Why  string `json:"why"`
		Kind string `json:"kind"`
		DB   struct {
			Engine string `json:"engine"`
			Bytes  int64  `json:"bytes"`
		} `json:"db"`
		Uploads int64    `json:"uploads"`
		Free    int64    `json:"free"`
		Count   int      `json:"count"`
		Warn    []string `json:"warn"`
	}]
	if why, ok := a.LabData(core.OnlyDBs(ss, "preview", "check", name, "--json"), previewCheck, &l); !ok {
		msg := labWhy(why)
		if msg == "" {
			msg = "gagal memeriksa situs ini"
		}
		core.WriteError(w, 502, msg)
		return
	}
	c := &l.V
	if !checkWhy[c.Why] || !c.OK && c.Why == "" {
		c.Why = "unknown"
	}
	c.OK = c.OK && c.Why == ""
	if c.Warn == nil {
		c.Warn = []string{}
	}
	core.WriteJSON(w, 200, c)
}

// PreviewsBranches: GET /api/sites/{name}/previews/branches. The branches at the Git server, each with the address that its copy would get.
func PreviewsBranches(a *core.App, w http.ResponseWriter, r *http.Request, _ *store.Session) {
	name, ok := parentParam(a, w, r)
	if !ok {
		return
	}
	type branch struct {
		Name    string `json:"name"`
		Commit  string `json:"commit"`
		Copy    string `json:"copy"`    // the copy that this branch has already
		Address string `json:"address"` // the name that a new one would get
	}
	var l core.Lenient[struct {
		Default  string   `json:"default"`
		Branches []branch `json:"branches"`
	}]
	if why, ok := a.LabData([]string{"preview", "branches", name, "--json"}, previewGit, &l); !ok {
		msg := labWhy(why)
		if msg == "" {
			msg = "gagal membaca cabang dari server Git"
		}
		core.WriteError(w, 502, msg)
		return
	}
	all, _ := a.Copies()
	taken := nameTaken(a, all)
	rows := []branch{}
	for _, b := range l.V.Branches {
		if !branchOK(b.Name) {
			continue
		}
		if !hashRE.MatchString(b.Commit) {
			b.Commit = ""
		}
		if !core.SiteRE.MatchString(b.Copy) {
			b.Copy, b.Address = "", copyAddress(name, b.Name, taken)
		}
		rows = append(rows, b)
	}
	core.WriteJSON(w, 200, map[string]any{"default": store.Clean(l.V.Default, 200), "branches": rows})
}

func createDetail(site, branch string) string { return site + " <- " + branch }

// PreviewCreate: POST /api/sites/{name}/previews {branch, data: copy|empty, uploads}. The number of copies and the free space are checked by lab, at the moment
// that it is its turn.
func PreviewCreate(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := parentParam(a, w, r)
	if !ok {
		return
	}
	var in struct {
		Branch, Data string
		Uploads      bool
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if !branchOK(in.Branch) {
		core.WriteError(w, 400, "nama branch tidak valid")
		return
	}
	if in.Data != "copy" && in.Data != "empty" {
		core.WriteError(w, 400, "isi salinan: copy atau empty")
		return
	}
	all, _ := a.Copies()
	for _, n := range all.Of(name) {
		if all.By[n].Branch == in.Branch {
			core.WriteError(w, 409, "cabang ini sudah punya salinan")
			return
		}
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	args := []string{"preview", "create", name, "--branch", in.Branch, "--data", in.Data}
	if in.Uploads {
		args = append(args, "--uploads")
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "preview_create", createDetail(name, in.Branch), core.OnlyDBs(ss, args...), ""))
}

// PreviewsSettings: POST /api/sites/{name}/previews/settings {auto, steps}. What is left out stays as it is. A push runs these steps without a person, like the
// webhook of the site, so it asks for the password.
func PreviewsSettings(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, ok := parentParam(a, w, r)
	if !ok {
		return
	}
	var in struct {
		Auto  *bool    `json:"auto"`
		Steps []string `json:"steps"`
	}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	args := []string{"preview", "settings", name}
	if in.Auto != nil {
		args = append(args, "--auto", map[bool]string{true: "on", false: "off"}[*in.Auto])
	}
	if in.Steps != nil {
		if len(in.Steps) == 0 || len(in.Steps) > 12 || slices.ContainsFunc(in.Steps, func(s string) bool { return !stepRE.MatchString(s) }) {
			core.WriteError(w, 400, "pilih 1-12 langkah")
			return
		}
		args = append(args, "--steps", strings.Join(in.Steps, ","))
	}
	if len(args) == 3 {
		core.WriteError(w, 400, "tidak ada yang diubah")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "preview_settings", name, a.Mutate(args, ""))
}

// copyParam: the copy in the path. It is looked up in the record, not among the sites: one that stopped halfway has no site, and can still be removed.
func copyParam(a *core.App, w http.ResponseWriter, r *http.Request) (string, core.Copy, bool) {
	name := r.PathValue("name")
	if !core.SiteRE.MatchString(name) {
		core.WriteError(w, 400, "nama situs tidak valid")
		return "", core.Copy{}, false
	}
	all, known := a.Copies()
	if !known {
		core.WriteError(w, 409, "catatan salinan uji tidak terbaca, jadi tidak ada yang diubah")
		return "", core.Copy{}, false
	}
	c, ok := all.By[name]
	if !ok {
		core.WriteError(w, 404, "salinan tidak ada")
	}
	return name, c, ok
}

// PreviewUpdate: POST /api/sites/{copy}/preview/update.
func PreviewUpdate(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, _, ok := copyParam(a, w, r)
	if !ok {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) || !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "preview_update", name, []string{"preview", "update", name}, ""))
}

// PreviewRefill: POST /api/sites/{copy}/preview/refill. A copy that started empty stays free of real data: it may have a public address because of that.
func PreviewRefill(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, c, ok := copyParam(a, w, r)
	if !ok {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if c.Data == "empty" {
		core.WriteError(w, 409, "salinan ini dimulai kosong, jadi tidak ada isi yang disalin ulang")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsync(ss, a.ClientIP(r), "preview_refill", name, core.OnlyDBs(ss, "preview", "refill", name), ""))
}

// PreviewKeep: POST /api/sites/{copy}/preview/keep. Only a reminder, so no password.
func PreviewKeep(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, _, ok := copyParam(a, w, r)
	if !ok {
		return
	}
	var in struct{}
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "preview_keep", name, a.Mutate([]string{"preview", "keep", name}, ""))
}

// PreviewNet: POST /api/sites/{copy}/preview/net {for: 1h|8h|always|off}. While it is open, a key that is stored in the database or the code works again, so only an
// admin in the browser can open it. Closing needs no password.
func PreviewNet(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, _, ok := copyParam(a, w, r)
	if !ok {
		return
	}
	var in struct {
		For string `json:"for"`
	}
	if !core.DecodeJSON(w, r, &in) || !core.AdminOnly(w, ss) {
		return
	}
	if !netFor[in.For] {
		core.WriteError(w, 400, "lama: 1h, 8h, always, atau off")
		return
	}
	if in.For != "off" && !a.RequireStepUp(w, ss) {
		return
	}
	a.Record(w, ss, a.ClientIP(r), "preview_net", in.For+" "+name, a.Mutate([]string{"preview", "net", name, "--for", in.For}, ""))
}

// PreviewRemove: POST /api/sites/{copy}/preview/remove {confirm}.
func PreviewRemove(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session) {
	name, _, ok := copyParam(a, w, r)
	if !ok {
		return
	}
	var in struct{ Confirm string }
	if !core.DecodeJSON(w, r, &in) {
		return
	}
	if in.Confirm != name {
		core.WriteError(w, 400, "ketik ulang nama situs untuk konfirmasi")
		return
	}
	if !a.RequireStepUp(w, ss) {
		return
	}
	core.RespondAsync(w, a.StartAsyncThen(ss, a.ClientIP(r), "preview_remove", name, []string{"preview", "remove", name}, "", func() { forget(a, name) }))
}

// copyOf: what a site is a test copy of, nil for a normal one.
func copyOf(all core.Copies, name string) *CopyOf {
	c, ok := all.By[name]
	if !ok {
		return nil
	}
	return &CopyOf{Parent: c.Parent, Branch: store.Clean(c.Branch, 200), State: c.State}
}

// realCopy: the site whose real data this copy holds, "" when it is not a copy or started empty.
func realCopy(a *core.App, name string) string {
	if all, _ := a.Copies(); all.By[name].Parent != "" && all.By[name].RealData() {
		return all.By[name].Parent
	}
	return ""
}

// oldState: which copies nobody uses. Only lab knows when a copy was last opened, so its answer is kept until something changes.
type oldState struct {
	mu    sync.Mutex
	gen   uint64
	at    time.Time
	names []string
	ok    bool
}

const (
	oldEvery = time.Hour
	oldRetry = 5 * time.Minute // after an answer that could not be read
)

// OldCopies: the copies that were not opened and got no push for a long time. ok is false when that could not be read.
func OldCopies(a *core.App) (names []string, ok bool) {
	all, known := a.Copies()
	if !known {
		return nil, false
	}
	since := a.Now().Unix() - all.RemindDays()*86400
	may := false // without one that is old enough there is nothing to ask
	for _, c := range all.By {
		may = may || max(c.Created, c.Updated, c.Pushed, c.Kept) < since
	}
	if !may {
		return nil, true
	}
	s := core.Local[oldState](a, "old-copies")
	s.mu.Lock()
	defer s.mu.Unlock()
	keep := oldEvery
	if !s.ok {
		keep = oldRetry
	}
	if age := a.Now().Sub(s.at); s.gen == a.MutGen.Load() && !s.at.IsZero() && age >= 0 && age < keep {
		return s.names, s.ok
	}
	s.gen, s.at, s.names = a.MutGen.Load(), a.Now(), nil
	var l core.Lenient[previewList]
	if _, s.ok = a.LabData([]string{"preview", "list", "--json"}, previewRead, &l); s.ok {
		for _, c := range l.V.Copies {
			if _, there := all.By[c.Name]; there && c.Old && c.State != "removing" {
				s.names = append(s.names, c.Name)
			}
		}
		slices.Sort(s.names)
	}
	return s.names, s.ok
}
