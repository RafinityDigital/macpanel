package core

import (
	"context"
	"errors"
	"net/http"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/RafinityDigital/macpanel/internal/store"
)

const MaxOutput = 256 << 10

type limitedBuf struct {
	mu sync.Mutex
	b  []byte
}

// String returns the output with its progress lines already compacted (compacting while writing happens only above the limit).
func (l *limitedBuf) String() string {
	l.mu.Lock()
	defer l.mu.Unlock()
	return store.CompactProgress(string(l.b))
}

func (l *limitedBuf) Write(p []byte) (int, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.b = append(l.b, p...)
	if len(l.b) > MaxOutput {
		// An image pull writes hundreds of KB of nearly identical progress lines; compact them first so that the result message at the end is not dropped too.
		l.b = []byte(store.CompactProgress(string(l.b)))
	}
	if len(l.b) > MaxOutput {
		// Still too large: keep the start and the end, drop the middle (the final result is at the end).
		head := l.b[:HeadKeep]
		tail := l.b[len(l.b)-(MaxOutput-HeadKeep-len(cutMark)):]
		l.b = append(append(append([]byte{}, head...), cutMark...), tail...)
	}
	return len(p), nil // always "success" so that the process does not get stuck
}

const HeadKeep = 16 << 10

var cutMark = []byte("\n[... bagian tengah dipotong ...]\n")

type Result struct {
	Code     int
	Out      string
	TimedOut bool
}

// urlPassRE: the password in an address such as mysql://user:password@host.
var urlPassRE = regexp.MustCompile(`(://[^\s:/@"\\]*:)[^\s@/"\\]+@`)

var scrubRE = regexp.MustCompile(`(?i)((?:pass(?:word)?|token|secret|key)\s*[=:]\s*)\S+|(Bearer\s+)\S+|[A-Za-z0-9_\-]{40,}`)

func Scrub(s string) string {
	s = urlPassRE.ReplaceAllString(s, "${1}[disamarkan]@")
	return scrubRE.ReplaceAllStringFunc(s, func(m string) string {
		if i := strings.IndexAny(m, "=:"); i >= 0 {
			return m[:i+1] + " [disamarkan]"
		}
		if strings.HasPrefix(strings.ToLower(m), "bearer") {
			return "Bearer [disamarkan]"
		}
		return "[disamarkan]"
	})
}

// RunLab is the only way the panel touches the system: the `lab` binary (fixed path), argv as a list (no shell), a clean env, a timeout, an output limit, and
// the whole process group is killed on a timeout.
func (a *App) RunLab(args []string, stdin string) Result {
	return a.RunLabTimeout(args, stdin, a.Timeout)
}

func (a *App) RunLabTimeout(args []string, stdin string, timeout time.Duration) Result {
	return a.runLab(args, stdin, timeout, nil, nil)
}

// RunLabHiding = RunLab for a command that gets a secret through stdin: every text in hide is masked before anything else looks at the output.
func (a *App) RunLabHiding(args []string, stdin string, hide []string) Result {
	return a.runLab(args, stdin, a.Timeout, hide, nil)
}

// StopGrace: the time lab gets to clean up after itself once its time limit has run out (deleting the folder, database, and worker it has just created).
var StopGrace = 30 * time.Second

func (a *App) labCmd(ctx context.Context, args []string, stdin string) *exec.Cmd {
	cmd := exec.CommandContext(ctx, a.LabBin, args...)
	cmd.Env = []string{"PATH=/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin", "HOME=" + a.Home, "MACPANEL_HOME=" + a.Root, "LANG=en_US.UTF-8", "MACPANEL_LANG=id"} // id: what the UI translates from
	cmd.Dir = a.Home
	cmd.Stdin = strings.NewReader(stdin)
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	return cmd
}

// LabPlain returns what lab prints without masking anything. Only for a form that must show exactly what is stored: a masked value would be saved over the real
// one. The result must never reach a job, the audit trail or a log, and the route needs the same guards as the one for .env.
func (a *App) LabPlain(args []string, timeout time.Duration) ([]byte, error) {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	cmd := a.labCmd(ctx, args, "")
	cmd.WaitDelay = time.Second
	return cmd.Output()
}

// LabData runs a lab command that answers with JSON and decodes it into v. The JSON is decoded before anything is masked: masking the raw text can swallow a
// closing quote (`"DB_PASSWORD=x"`), and then the whole answer is lost. The caller masks (Scrub) every text that comes from an app or a log. When it fails, the
// reason that lab gave is returned, masked.
func (a *App) LabData(args []string, timeout time.Duration, v any) (reason string, ok bool) {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	cmd := a.labCmd(ctx, args, "")
	cmd.Cancel = func() error { return syscall.Kill(-cmd.Process.Pid, syscall.SIGTERM) }
	cmd.WaitDelay = StopGrace
	out, err := cmd.Output()
	if err == nil && ParseLabJSON(string(out), v) {
		return "", true
	}
	var ee *exec.ExitError
	if errors.As(err, &ee) {
		return Scrub(string(ee.Stderr)), false
	}
	return "", false
}

// scrubValues masks every text inside decoded JSON.
func scrubValues(v any) any {
	switch x := v.(type) {
	case string:
		return Scrub(x)
	case []any:
		for i := range x {
			x[i] = scrubValues(x[i])
		}
	case map[string]any:
		for k := range x {
			x[k] = scrubValues(x[k])
		}
	}
	return v
}

// Hide masks texts that are known to be secret, on top of the shapes that Scrub recognizes. The longest goes first, so that nothing is left of a text that
// contains another one.
func Hide(s string, secrets []string) string {
	for _, x := range slices.SortedStableFunc(slices.Values(secrets), func(x, y string) int { return len(y) - len(x) }) {
		if x != "" {
			s = strings.ReplaceAll(s, x, "[disamarkan]")
		}
	}
	return s
}

// runLab: onTick (optional) is called every 2 seconds with the output so far (already scrubbed) while the command runs. hide: texts that must not be in the
// result or the progress (Hide).
func (a *App) runLab(args []string, stdin string, timeout time.Duration, hide []string, onTick func(string)) Result {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	cmd := a.labCmd(ctx, args, stdin)
	// SIGTERM first: lab undoes its half-finished work (cli/labcli/undo.py). What is not finished after StopGrace gets SIGKILL.
	cmd.Cancel = func() error { return syscall.Kill(-cmd.Process.Pid, syscall.SIGTERM) }
	cmd.WaitDelay = StopGrace
	var buf limitedBuf
	cmd.Stdout, cmd.Stderr = &buf, &buf
	if onTick != nil {
		done := make(chan struct{})
		defer close(done)
		go func() {
			tk := time.NewTicker(2 * time.Second)
			defer tk.Stop()
			seen := 0
			for {
				select {
				case <-done:
					return
				case <-tk.C:
					cur := buf.String()
					if len(hide) > 0 { // half a secret at the end would not be recognized yet
						cur = cur[:strings.LastIndexByte(cur, '\n')+1]
					}
					if len(cur) != seen {
						seen = len(cur)
						onTick(Scrub(Hide(cur, hide)))
					}
				}
			}
		}()
	}
	err := cmd.Run()
	if ctx.Err() != nil && cmd.Process != nil {
		_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL) // the rest of the process group, including children that ignore SIGTERM
	}
	res := Result{Out: Scrub(Hide(buf.String(), hide))}
	var ee *exec.ExitError
	switch {
	case ctx.Err() == context.DeadlineExceeded:
		res.TimedOut, res.Code = true, -1
	case errors.As(err, &ee):
		res.Code = ee.ExitCode()
	case err != nil:
		res.Code, res.Out = -1, "gagal menjalankan: "+err.Error()
	}
	return res
}

var SiteRE = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?$`)

var DbRE = regexp.MustCompile(`^[a-z][a-z0-9_]{0,31}$`)

var NumRE = regexp.MustCompile(`^[0-9]{1,5}$`)

var ProtectedSites = map[string]bool{"home": true, "nginx": true, "db": true, "kuma": true, "stats": true, "hello": true, "panel": true}

var BlockedPorts = map[int]bool{3306: true, 3307: true, 5432: true, 6379: true, 9100: true, 22: true}

var phpVerRE = regexp.MustCompile(`^(\d)\.(\d{1,2})$`)

// ValidPHP: a valid PHP series = numeric major.minor, 8.2 or newer. There is no fixed list, so 8.6, 8.7, and so on are accepted right away without a code
// change. The value is used in socket names and lab arguments, so its form is strictly limited.
func ValidPHP(v string) bool {
	m := phpVerRE.FindStringSubmatch(v)
	if m == nil {
		return false
	}
	maj, _ := strconv.Atoi(m[1])
	min, _ := strconv.Atoi(m[2])
	return maj > 8 || (maj == 8 && min >= 2)
}

// UnderDev returns the real path (symlinks followed) when it is below ~/MacPanel/wwwroot.
func (a *App) UnderDev(p string) (string, error) {
	if p == "" || strings.ContainsAny(p, "\x00\n\r") {
		return "", errors.New("path tidak valid")
	}
	if strings.HasPrefix(p, "~/") {
		p = filepath.Join(a.Home, p[2:])
	}
	if !filepath.IsAbs(p) {
		return "", errors.New("path harus absolut atau diawali ~/")
	}
	real, err := filepath.EvalSymlinks(filepath.Clean(p))
	if err != nil {
		return "", errors.New("folder tidak ada")
	}
	root, err := filepath.EvalSymlinks(a.Wwwroot)
	if err != nil || !strings.HasPrefix(real+"/", root+"/") || real == root {
		return "", errors.New("folder harus di bawah ~/MacPanel/wwwroot")
	}
	return real, nil
}

func (a *App) ValidTarget(t string) (string, error) {
	if NumRE.MatchString(t) {
		n, _ := strconv.Atoi(t)
		if n < 1024 || n > 65535 || BlockedPorts[n] {
			return "", errors.New("port tidak diizinkan (1024-65535, bukan port layanan inti)")
		}
		return t, nil
	}
	real, err := a.UnderDev(t)
	if err != nil {
		return "", err
	}
	if fi, err := StatDir(real); err != nil || !fi {
		return "", errors.New("target bukan folder")
	}
	return real, nil
}

func (a *App) ValidEnvFile(p string) (string, error) {
	real, err := a.UnderDev(filepath.Dir(p))
	if err != nil {
		return "", err
	}
	b := filepath.Base(p)
	if b != ".env" && !strings.HasPrefix(b, ".env.") || strings.ContainsAny(b, "/\x00") {
		return "", errors.New("file harus bernama .env atau .env.*")
	}
	return filepath.Join(real, b), nil
}

// Record saves the result of an action in the job and audit tables, then answers the client.
func (a *App) Record(w http.ResponseWriter, ss *store.Session, ip, action, detail string, res Result) {
	if res.Code == codeBusy { // nothing was run: this is not a failed job, and the client may try again
		a.Store.Audit(ss.User, action, detail+" -> sibuk, tidak dijalankan", ip, a.Now())
		WriteError(w, 409, errBusy.Error())
		return
	}
	status := "ok"
	switch {
	case res.TimedOut:
		status = "timeout"
	case res.Code != 0:
		status = "gagal"
	}
	id := a.Store.AddJob(ss.User, action+" "+detail, status, res.Out, res.Code, a.Now())
	a.Store.Audit(ss.User, action, detail+" -> "+status, ip, a.Now())
	code := 200
	if status != "ok" {
		code = 422
	}
	WriteJSON(w, code, map[string]any{"job": id, "status": status, "output": res.Out})
}

// QuickWait: how long a quick action waits for a long one (update, clone, restore: can take 30 minutes or more). After that the user has left the page, and an
// action that still runs later (e.g. deleting a site) comes as a surprise.
var QuickWait = 20 * time.Second

var errBusy = errors.New("aksi panjang lain masih berjalan, jadi tidak ada yang diubah; ulangi setelah selesai")

// codeBusy is never used by lab as an exit code, so a Busy result can be recognized.
const codeBusy = 75

// LockQuick takes Mu for one quick action. false = still in use after QuickWait; do not run anything.
func (a *App) LockQuick() bool {
	for end := time.Now().Add(QuickWait); !a.Mu.TryLock(); time.Sleep(50 * time.Millisecond) {
		if time.Now().After(end) {
			return false
		}
	}
	return true
}

// LockOr409 = LockQuick for handlers that answer by themselves.
func (a *App) LockOr409(w http.ResponseWriter) bool {
	if a.LockQuick() {
		return true
	}
	WriteError(w, 409, errBusy.Error())
	return false
}

// Busy: the result of an action that was not run because LockQuick failed.
func Busy() Result { return Result{Code: codeBusy, Out: errBusy.Error()} }

func (a *App) Mutate(args []string, stdin string) Result {
	if !a.LockQuick() { // one mutating action at a time
		return Busy()
	}
	defer a.Mu.Unlock()
	defer a.MutGen.Add(1)
	return a.RunLab(args, stdin)
}

func StatusOf(res Result) string {
	switch {
	case res.TimedOut:
		return "timeout"
	case res.Code != 0:
		return "gagal"
	}
	return "ok"
}

// ExitPartial: the lab exit code for "partly succeeded" (e.g. some packages were upgraded, but others were left behind or broken). Only the actions in
// PartialActions use this meaning; other actions stay "gagal" for any code other than 0.
const ExitPartial = 3

var PartialActions = map[string]bool{
	"update_apply": true, "restore_run": true, "pkg_autoremove": true, "pkg_remove": true,
	"clean_run": true, "clean_installers": true, "clean_purge": true, "clean_agents": true, "clean_optimize": true, "clean_apps": true,
	"backup_run": true, // a database engine could not be dumped; the rest is saved
	"site_git":   true, // the code is cloned, but nothing in it can be served as is
}

// StartAsync runs a long action (install, update) in the background; the client follows it through GET /api/jobs/{id}.
func (a *App) StartAsync(ss *store.Session, ip, action, detail string, args []string, stdin string) int64 {
	return a.StartAsyncThen(ss, ip, action, detail, args, stdin, nil)
}

// StartAsyncThen = StartAsync with after (optional), which is called after lab has finished and BEFORE the job is marked as done, e.g. to drop a read cache so
// that a UI that reloads as soon as the job is done gets new data.
func (a *App) StartAsyncThen(ss *store.Session, ip, action, detail string, args []string, stdin string, after func()) int64 {
	return a.startAsync(ss, ip, action, detail, args, stdin, a.LongTimeout, nil, after)
}

// UrgentWait: how long an urgent action waits for another one.
var UrgentWait = 5 * time.Second

// StartUrgent = StartAsyncThen for what cannot wait: a backup or an update can hold Mu for half an hour. After UrgentWait it runs next to the other action, as it
// would from the terminal. Only for a command that has a lock of its own around the files that it writes.
func (a *App) StartUrgent(ss *store.Session, ip, action, detail string, args []string, stdin string, after func()) int64 {
	return a.startWith(a.lockSoon, ss, ip, action, detail, args, stdin, a.LongTimeout, nil, after)
}

// lockSoon gives the function that lets go of Mu; it does nothing when Mu could not be taken in time.
func (a *App) lockSoon() func() {
	for end := time.Now().Add(UrgentWait); !a.Mu.TryLock(); time.Sleep(50 * time.Millisecond) {
		if time.Now().After(end) {
			return func() {}
		}
	}
	return a.Mu.Unlock
}

// MutateSoon = Mutate for the same kind of command: it never answers that something else is running.
func (a *App) MutateSoon(args []string, stdin string) Result {
	defer a.lockSoon()()
	defer a.MutGen.Add(1)
	return a.RunLab(args, stdin)
}

func (a *App) lockLong() func() {
	a.Mu.Lock()
	return a.Mu.Unlock
}

// CutoverLimit: changing the database version and moving the Docker data. Past the limit, lab gets SIGKILL and its automatic restore does not run.
const CutoverLimit = 3 * time.Hour

// InstallLimit: a database engine is a download of tens to hundreds of MB; on a slow connection LongTimeout runs out first.
const InstallLimit = time.Hour

// StartAsyncLimit = StartAsync with its own time limit, for actions that legitimately run longer than LongTimeout.
func (a *App) StartAsyncLimit(ss *store.Session, ip, action, detail string, args []string, stdin string, limit time.Duration) int64 {
	return a.startAsync(ss, ip, action, detail, args, stdin, limit, nil, nil)
}

// StartAsyncHiding = StartAsync for a command that receives secrets through stdin. A build or an app may print them, and the output of a job is kept: every
// text in hide is masked before it is stored.
func (a *App) StartAsyncHiding(ss *store.Session, ip, action, detail string, args []string, stdin string, hide []string) int64 {
	return a.startAsync(ss, ip, action, detail, args, stdin, a.LongTimeout, hide, nil)
}

func (a *App) startAsync(ss *store.Session, ip, action, detail string, args []string, stdin string, limit time.Duration, hide []string, after func()) int64 {
	return a.startWith(a.lockLong, ss, ip, action, detail, args, stdin, limit, hide, after)
}

func (a *App) startWith(lock func() func(), ss *store.Session, ip, action, detail string, args []string, stdin string, limit time.Duration, hide []string, after func()) int64 {
	// Long actions share one lock: one that comes later really waits in the queue, so its status is "antre" until it gets the lock.
	id := a.Store.AddJob(ss.User, action+" "+detail, store.JobQueued, "", 0, a.Now())
	a.Store.Audit(ss.User, action, detail+" -> mulai", ip, a.Now())
	user := ss.User
	a.BG.Add(1)
	go func() {
		defer a.BG.Done()
		unlock := lock()
		a.Store.MarkJobStarted(id, a.Now())
		res := a.runLab(args, stdin, limit, hide, func(s string) { a.Store.SetJobProgress(id, store.CompactProgress(s)) })
		a.MutGen.Add(1)
		unlock()
		if after != nil {
			after()
		}
		st := StatusOf(res)
		if st == "gagal" && res.Code == ExitPartial && PartialActions[action] {
			st = store.JobPartial
		}
		a.Store.FinishJob(id, st, res.Code, res.Out, a.Now())
		a.Store.Audit(user, action, detail+" -> "+st, ip, a.Now())
	}()
	return id
}

func RespondAsync(w http.ResponseWriter, id int64) {
	WriteJSON(w, 202, map[string]any{"job": id, "status": store.JobQueued})
}

// LabSecret runs lab with a password through stdin and makes sure that it never appears in an error.
func (a *App) LabSecret(w http.ResponseWriter, args []string, pw string) (map[string]any, bool) {
	stdin := ""
	if pw != "" {
		args = append(args, "--password-stdin")
		stdin = pw + "\n"
	}
	res := a.Mutate(args, stdin)
	if res.Code == codeBusy {
		WriteError(w, 409, errBusy.Error())
		return nil, false
	}
	var out map[string]any
	if res.Code != 0 || !ParseLabJSON(res.Out, &out) {
		msg := strings.TrimSpace(Scrub(res.Out))
		if pw != "" {
			msg = strings.ReplaceAll(msg, pw, "***")
		}
		if len(msg) > 300 {
			msg = msg[:300]
		}
		WriteError(w, 422, msg)
		return nil, false
	}
	return out, true
}

func LabJSON(a *App, w http.ResponseWriter, args []string, timeout time.Duration, msg string) {
	raw, ok := LabMap(a, args, timeout)
	if !ok {
		WriteError(w, 502, msg)
		return
	}
	WriteJSON(w, 200, raw)
}

// LabMap is what LabJSON answers with, for a handler that adds something of its own.
func LabMap(a *App, args []string, timeout time.Duration) (map[string]any, bool) {
	var raw map[string]any
	if _, ok := a.LabData(args, timeout, &raw); !ok || raw == nil {
		return nil, false
	}
	out, ok := scrubValues(raw).(map[string]any)
	return out, ok
}
