package core

import (
	"context"
	"errors"
	"net/http"
	"os/exec"
	"path/filepath"
	"regexp"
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

// String mengembalikan keluaran dengan baris progres sudah dipadatkan (pemadatan saat menulis hanya berjalan di atas batas).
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
		// Pull image menulis ratusan KB baris progres yang hampir sama; padatkan dulu agar pesan hasil di akhir tidak ikut terbuang.
		l.b = []byte(store.CompactProgress(string(l.b)))
	}
	if len(l.b) > MaxOutput {
		// Masih terlalu besar: simpan awal dan akhir, buang bagian tengah (hasil akhir ada di ujung).
		head := l.b[:HeadKeep]
		tail := l.b[len(l.b)-(MaxOutput-HeadKeep-len(cutMark)):]
		l.b = append(append(append([]byte{}, head...), cutMark...), tail...)
	}
	return len(p), nil // selalu "sukses" agar proses tidak macet
}

const HeadKeep = 16 << 10

var cutMark = []byte("\n[... bagian tengah dipotong ...]\n")

type Result struct {
	Code     int
	Out      string
	TimedOut bool
}

var scrubRE = regexp.MustCompile(`(?i)((?:pass(?:word)?|token|secret|key)\s*[=:]\s*)\S+|(Bearer\s+)\S+|[A-Za-z0-9_\-]{40,}`)

func Scrub(s string) string {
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

// runLab satu-satunya cara panel menyentuh sistem: biner `lab` (path tetap), argv berupa list (tanpa shell),
// env dibersihkan, timeout, batas output, seluruh grup proses dimatikan saat timeout.
func (a *App) RunLab(args []string, stdin string) Result {
	return a.RunLabTimeout(args, stdin, a.Timeout)
}

func (a *App) RunLabTimeout(args []string, stdin string, timeout time.Duration) Result {
	return a.runLab(args, stdin, timeout, nil)
}

// StopGrace: waktu untuk lab membereskan sendiri setelah batas waktunya habis (menghapus folder, database, dan worker yang baru dibuat).
var StopGrace = 30 * time.Second

// runLab: onTick (opsional) dipanggil tiap 2 detik dengan keluaran sementara (sudah disamarkan) selama perintah berjalan.
func (a *App) runLab(args []string, stdin string, timeout time.Duration, onTick func(string)) Result {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, a.LabBin, args...)
	cmd.Env = []string{"PATH=/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin", "HOME=" + a.Home, "MACPANEL_HOME=" + a.Root, "LANG=en_US.UTF-8"}
	cmd.Dir = a.Home
	cmd.Stdin = strings.NewReader(stdin)
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	// SIGTERM dulu: lab membatalkan pekerjaan setengah jadinya (cli/labcli/undo.py). Yang belum selesai setelah StopGrace di-SIGKILL.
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
					if cur := buf.String(); len(cur) != seen {
						seen = len(cur)
						onTick(Scrub(cur))
					}
				}
			}
		}()
	}
	err := cmd.Run()
	if ctx.Err() != nil && cmd.Process != nil {
		_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL) // sisa grup proses, termasuk anak yang mengabaikan SIGTERM
	}
	res := Result{Out: Scrub(buf.String())}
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

// ValidPHP: seri PHP sah = mayor.minor numerik, 8.2 atau lebih baru. Tidak memakai daftar tetap, supaya 8.6, 8.7, dst. langsung
// diterima tanpa mengubah kode. Nilai ini dipakai dalam nama soket dan argumen lab, jadi bentuknya dibatasi ketat.
func ValidPHP(v string) bool {
	m := phpVerRE.FindStringSubmatch(v)
	if m == nil {
		return false
	}
	maj, _ := strconv.Atoi(m[1])
	min, _ := strconv.Atoi(m[2])
	return maj > 8 || (maj == 8 && min >= 2)
}

// UnderDev mengembalikan path nyata (symlink diikuti) bila berada di bawah ~/MacPanel/wwwroot.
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

// Record menyimpan hasil aksi ke tabel job dan audit, lalu menjawab klien.
func (a *App) Record(w http.ResponseWriter, ss *store.Session, ip, action, detail string, res Result) {
	if res.Code == codeBusy { // tidak ada yang dijalankan: bukan pekerjaan yang gagal, dan klien boleh mengulanginya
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

// QuickWait: berapa lama aksi cepat menunggu aksi panjang (pembaruan, kloning, pemulihan: bisa 30 menit atau lebih). Lewat dari itu pemakai sudah
// meninggalkan halamannya, dan aksi yang tetap dijalankan belakangan (mis. hapus situs) mengejutkan.
var QuickWait = 20 * time.Second

var errBusy = errors.New("aksi panjang lain masih berjalan, jadi tidak ada yang diubah; ulangi setelah selesai")

// codeBusy tidak pernah dipakai lab sebagai kode keluar, jadi hasil Busy bisa dikenali.
const codeBusy = 75

// LockQuick mengambil Mu untuk satu aksi cepat. false = masih dipakai setelah QuickWait; jangan jalankan apa pun.
func (a *App) LockQuick() bool {
	for end := time.Now().Add(QuickWait); !a.Mu.TryLock(); time.Sleep(50 * time.Millisecond) {
		if time.Now().After(end) {
			return false
		}
	}
	return true
}

// LockOr409 = LockQuick untuk handler yang menjawab sendiri.
func (a *App) LockOr409(w http.ResponseWriter) bool {
	if a.LockQuick() {
		return true
	}
	WriteError(w, 409, errBusy.Error())
	return false
}

// Busy: hasil aksi yang tidak dijalankan karena LockQuick gagal.
func Busy() Result { return Result{Code: codeBusy, Out: errBusy.Error()} }

func (a *App) Mutate(args []string, stdin string) Result {
	if !a.LockQuick() { // satu aksi mutasi pada satu waktu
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

// StartAsync menjalankan aksi lama (install, update) di latar belakang; klien memantau lewat GET /api/jobs/{id}.
// ExitPartial: kode keluar lab untuk "sebagian berhasil" (mis. sebagian paket naik, tetapi ada yang tertinggal atau rusak).
// Hanya aksi di PartialActions yang memakai arti ini; aksi lain tetap "gagal" untuk kode bukan 0.
const ExitPartial = 3

var PartialActions = map[string]bool{
	"update_apply": true, "restore_run": true, "pkg_autoremove": true, "pkg_remove": true,
	"clean_run": true, "clean_installers": true, "clean_purge": true, "clean_agents": true, "clean_optimize": true, "clean_apps": true,
	"backup_run": true, // ada mesin database yang tidak bisa di-dump; sisanya tersimpan
	"site_git":   true, // the code is cloned, but nothing in it can be served as is
}

func (a *App) StartAsync(ss *store.Session, ip, action, detail string, args []string, stdin string) int64 {
	return a.StartAsyncThen(ss, ip, action, detail, args, stdin, nil)
}

// StartAsyncThen = StartAsync dengan after (opsional) yang dipanggil setelah lab selesai dan SEBELUM job ditandai selesai,
// mis. membuang cache bacaan supaya UI yang memuat ulang begitu job selesai mendapat data baru.
func (a *App) StartAsyncThen(ss *store.Session, ip, action, detail string, args []string, stdin string, after func()) int64 {
	return a.startAsync(ss, ip, action, detail, args, stdin, a.LongTimeout, after)
}

// CutoverLimit: ganti versi database dan pemindahan data Docker. Lewat batas, lab di-SIGKILL dan pemulihan otomatisnya tidak jalan.
const CutoverLimit = 3 * time.Hour

// InstallLimit: a database engine is a download of tens to hundreds of MB; on a slow connection LongTimeout runs out first.
const InstallLimit = time.Hour

// StartAsyncLimit = StartAsync dengan batas waktu sendiri, untuk aksi yang sah berjalan lebih lama dari LongTimeout.
func (a *App) StartAsyncLimit(ss *store.Session, ip, action, detail string, args []string, stdin string, limit time.Duration) int64 {
	return a.startAsync(ss, ip, action, detail, args, stdin, limit, nil)
}

func (a *App) startAsync(ss *store.Session, ip, action, detail string, args []string, stdin string, limit time.Duration, after func()) int64 {
	// Aksi panjang berbagi satu kunci: yang datang belakangan benar-benar antre, jadi statusnya "antre" sampai kunci didapat.
	id := a.Store.AddJob(ss.User, action+" "+detail, store.JobQueued, "", 0, a.Now())
	a.Store.Audit(ss.User, action, detail+" -> mulai", ip, a.Now())
	user := ss.User
	a.BG.Add(1)
	go func() {
		defer a.BG.Done()
		a.Mu.Lock()
		a.Store.MarkJobStarted(id, a.Now())
		res := a.runLab(args, stdin, limit, func(s string) { a.Store.SetJobProgress(id, store.CompactProgress(s)) })
		a.MutGen.Add(1)
		a.Mu.Unlock()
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

// LabSecret menjalankan lab dengan kata sandi lewat stdin dan menjaga agar tidak pernah muncul di galat.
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
	res := a.RunLabTimeout(args, "", timeout)
	var raw map[string]any
	if res.Code != 0 || !ParseLabJSON(res.Out, &raw) {
		WriteError(w, 502, msg)
		return
	}
	WriteJSON(w, 200, raw)
}
