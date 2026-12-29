package sites

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

// logBox is one App with its own site folder, wwwroot and log folder.
type logBox struct {
	t   *testing.T
	a   *core.App
	www string
}

type logReply struct {
	Lines []string
	File  string
	Kinds []struct {
		ID, PHP string
		Outside bool
	}
}

func newLogBox(t *testing.T) *logBox {
	t.Helper()
	d, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	b := &logBox{t: t, www: filepath.Join(d, "www"), a: &core.App{
		Home: d, Wwwroot: filepath.Join(d, "www"), SitesDir: filepath.Join(d, "sites"), LogDir: filepath.Join(d, "log/nginx/sites"),
		ErrLog: filepath.Join(d, "log/nginx/error.log"), TLD: "lab",
	}}
	for _, p := range []string{b.www, b.a.SitesDir, b.a.LogDir} {
		if err := os.MkdirAll(p, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	return b
}

func (b *logBox) write(path, text string) string {
	b.t.Helper()
	if !filepath.IsAbs(path) {
		path = filepath.Join(b.www, path)
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		b.t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(text), 0o644); err != nil {
		b.t.Fatal(err)
	}
	return path
}

func (b *logBox) link(target, at string) {
	b.t.Helper()
	at = filepath.Join(b.www, at)
	if err := os.MkdirAll(filepath.Dir(at), 0o755); err != nil {
		b.t.Fatal(err)
	}
	if err := os.Symlink(target, at); err != nil {
		b.t.Fatal(err)
	}
}

// php sets up a PHP site; root is relative to wwwroot.
func (b *logBox) php(name, root string) {
	b.t.Helper()
	dir := filepath.Join(b.www, root)
	if err := os.MkdirAll(dir, 0o755); err != nil {
		b.t.Fatal(err)
	}
	b.write(b.a.SiteFile(name), "server {\n    root "+dir+";\n    fastcgi_pass unix:/x/php-fpm-dev-8.4.sock;\n}")
}

func (b *logBox) static(name, root string) {
	b.t.Helper()
	if err := os.MkdirAll(filepath.Join(b.www, root), 0o755); err != nil {
		b.t.Fatal(err)
	}
	b.write(b.a.SiteFile(name), "server {\n    root "+filepath.Join(b.www, root)+";\n}")
}

func (b *logBox) get(name, query string, ss *store.Session) (int, logReply) {
	b.t.Helper()
	r := httptest.NewRequest(http.MethodGet, "/api/sites/"+name+"/logs?"+query, nil)
	r.SetPathValue("name", name)
	w := httptest.NewRecorder()
	Logs(b.a, w, r, ss)
	var out logReply
	if w.Code == 200 {
		if err := json.Unmarshal(w.Body.Bytes(), &out); err != nil {
			b.t.Fatal(err)
		}
	}
	return w.Code, out
}

var admin = &store.Session{Role: "admin"}

func (b *logBox) lines(name, kind string) string {
	b.t.Helper()
	code, r := b.get(name, "kind="+kind, admin)
	if code != 200 {
		b.t.Fatalf("%s %s: %d", name, kind, code)
	}
	return strings.Join(r.Lines, "\n")
}

func (b *logBox) kinds(name string) string {
	b.t.Helper()
	_, r := b.get(name, "kind=access", admin)
	ids := []string{}
	for _, k := range r.Kinds {
		if k.Outside {
			k.ID += "(luar)"
		}
		ids = append(ids, k.ID)
	}
	return strings.Join(ids, " ")
}

func visit(host, path, agent string) string {
	return fmt.Sprintf(`{"t":1798530686.788,"h":"%s","ip":"198.51.100.7","m":"GET","u":"%s","s":200,"b":110,"d":0.003,"a":"%s","r":"","v":"","l":"","f":"","c":"","p":0,"i":"d84caa28"}`, host, path, agent) + "\n"
}

// Only a site whose settings were saved in the panel has a log of its own; the visits to every site are in the log that all of them share.
func TestAccessLogOfASiteThatWasNeverSaved(t *testing.T) {
	b := newLogBox(t)
	b.static("toko", "toko")
	other := visit("blog.lab", `/cari?q=\",\"h\":\"toko.lab`, `x\",\"h\":\"toko.lab`)
	b.write(b.a.SitesLog(), visit("toko.lab", "/satu", "Firefox")+other+visit("toko-dua.lab", "/lain", "x")+"rusak ,\"h\":\"toko.lab\n"+visit("toko.public.invalid", "/dua?token=RAHASIA", `Mo\"zilla`))
	_, r := b.get("toko", "kind=access", admin)
	if len(r.Lines) != 2 || !strings.HasPrefix(r.Lines[0], "198.51.100.7 - - [") || !strings.HasSuffix(r.Lines[0], `] "GET /satu" 200 110 "-" "Firefox"`) || !strings.Contains(r.Lines[1], `"GET /dua?`) {
		t.Fatalf("%q", r.Lines)
	}
	if strings.Contains(r.Lines[1], "RAHASIA") {
		t.Error("a token in an address must be masked")
	}
}

// The log of the site itself is for a Mac where the shared one is not set up. The panel looks at every site twice a minute.
func TestAccessLogOfTheSiteItself(t *testing.T) {
	b := newLogBox(t)
	b.static("toko", "toko")
	own := filepath.Join(b.a.LogDir, "toko.log")
	probe := `127.0.0.1 - - [29/Dec/2026:14:00:00 +0700] "GET / HTTP/1.1" 200 5 "-" "panel-probe"` + "\n"
	b.write(own, strings.Repeat(probe, 200)+"kunjungan lama\n"+strings.Repeat(probe, 200))
	if got := b.lines("toko", "access"); got != "kunjungan lama" {
		t.Fatalf("without the shared log: %q", got)
	}
	b.write(b.a.SitesLog(), visit("toko.lab", "/baru", "x"))
	if got := b.lines("toko", "access"); !strings.Contains(got, "/baru") || strings.Contains(got, "lama") {
		t.Fatalf("with the shared log: %q", got)
	}
}

// Other sites can fill megabytes after the last visit to a quiet one, and a line can lie across two of the blocks that are read.
func TestQuietSiteIsFoundFarBack(t *testing.T) {
	b := newLogBox(t)
	b.static("toko", "toko")
	busy := strings.Repeat(visit("blog.lab", "/ramai", "x"), 3*logWindow/len(visit("blog.lab", "/ramai", "x")))
	for _, pad := range []int{0, 1, 90, 200} {
		text := strings.Repeat("-", pad) + "\n" + visit("toko.lab", "/satu", "x") + busy + visit("toko.lab", "/dua", "x") + busy
		b.write(b.a.SitesLog(), text)
		_, r := b.get("toko", "kind=access", admin)
		if len(r.Lines) != 2 || !strings.Contains(r.Lines[0], "/satu") || !strings.Contains(r.Lines[1], "/dua") {
			t.Fatalf("pad %d: %q", pad, r.Lines)
		}
	}
	var all strings.Builder
	for i := range 20000 {
		all.WriteString(visit("toko.lab", fmt.Sprintf("/n/x%dx", i), "x"))
	}
	b.write(b.a.SitesLog(), all.String())
	_, r := b.get("toko", "kind=access&n=500", admin)
	for i, l := range r.Lines {
		if !strings.Contains(l, fmt.Sprintf("/n/x%dx", 19500+i)) {
			t.Fatalf("line %d: %q", i, l)
		}
	}
	if len(r.Lines) != 500 {
		t.Fatal(len(r.Lines))
	}
	fault := "2026/12/29 10:00:00 [error] 1#0: *1 rusak, client: 198.51.100.7, server: "
	b.write(b.a.ErrLog, fault+"toko.lab, request: \"GET /jauh\"\n"+strings.Repeat(fault+"blog.lab, request: \"GET /\"\n", 2*logWindow/len(fault)))
	if got := b.lines("toko", "error"); !strings.Contains(got, "/jauh") {
		t.Fatalf("an old error of a quiet site: %q", got)
	}
}

// What fails at the public address is what the owner does not see himself.
func TestErrorsAtThePublicAddress(t *testing.T) {
	b := newLogBox(t)
	b.static("toko", "toko")
	b.write(b.a.ErrLog, "a, server: toko.lab, request: 1\nb, server: toko.public.invalid, request: 2\nc, server: toko.lab\nd, server: toko.lab2, request: 3\ne, server: mytoko.lab, request: 4\nf, server: tokoxlab, request: 5\n")
	if got := b.lines("toko", "error"); got != "a, server: toko.lab, request: 1\nb, server: toko.public.invalid, request: 2\nc, server: toko.lab" {
		t.Fatalf("%q", got)
	}
}

// A log that cannot be read is not an empty log: the UI shows an empty list as "No errors for this site".
func TestLogsUnreadableIsNotEmpty(t *testing.T) {
	if os.Geteuid() == 0 {
		t.Skip("root can read files with mode 0000")
	}
	b := newLogBox(t)
	b.php("toko", "toko/public")
	b.write("toko/storage/logs/.gitignore", "*")
	kinds := []string{"access", "error", "app", "php"}
	for _, kind := range kinds {
		if code, r := b.get("toko", "kind="+kind, admin); code != 200 || len(r.Lines) != 0 {
			t.Errorf("%s: a file that does not exist yet should return 200 and be empty, got %d %q", kind, code, r.Lines)
		}
	}
	for _, f := range []string{b.a.ErrLog, b.a.SitesLog(), phpLogPath(b.a, "8.4"), filepath.Join(b.www, "toko/storage/logs/laravel.log")} {
		b.write(f, "x\n")
		if err := os.Chmod(f, 0o000); err != nil {
			t.Fatal(err)
		}
	}
	for _, kind := range kinds {
		if code, _ := b.get("toko", "kind="+kind, admin); code != 500 {
			t.Errorf("%s: a file without read permission should return 500, got %d", kind, code)
		}
	}
}

// The folder itself can be closed too (another owner, or a disk macOS keeps from the panel). Saying "nothing logged yet" would send people looking elsewhere.
func TestLogFolderUnreadableIsNotEmpty(t *testing.T) {
	if os.Geteuid() == 0 {
		t.Skip("root reads folders with mode 0000")
	}
	for _, closed := range []string{"toko/storage/logs", "toko/storage", "blog/wp-content"} {
		b := newLogBox(t)
		b.php("toko", "toko/public")
		b.write("toko/storage/logs/laravel.log", "x\n")
		b.php("blog", "blog")
		b.write("blog/wp-content/debug.log", "x\n")
		dir, site := filepath.Join(b.www, closed), strings.Split(closed, "/")[0]
		if err := os.Chmod(dir, 0o000); err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = os.Chmod(dir, 0o755) })
		if code, r := b.get(site, "kind=app", admin); code != 500 {
			t.Errorf("%s: %d %q, want 500", closed, code, r.Lines)
		}
		if code, r := b.get(site, "kind=access", admin); code != 200 || len(r.Kinds) != 4 {
			t.Errorf("%s: the other logs must stay available: %d, kinds %+v", closed, code, r.Kinds)
		}
	}
}

func TestOnlyExistingLogKindsAreOffered(t *testing.T) {
	b := newLogBox(t)
	b.static("brosur", "brosur")
	b.php("kosong", "kosong")
	b.php("toko", "toko/public")
	b.write("toko/storage/logs/.gitignore", "*")
	b.php("blog", "blog")
	b.write("blog/wp-content/debug.log", "PHP Notice")
	b.write(b.a.SiteFile("api"), "server { location / { proxy_pass http://127.0.0.1:3000; } }")
	// Apache: nginx only passes requests on, so the folder and the PHP version come from the Apache vhost.
	b.a.ApacheDir = filepath.Join(b.a.Home, "apache")
	b.write("lawas/wp-content/debug.log", "PHP Notice: old\n")
	b.write(b.a.SiteFile("lawas"), "server {\n    location / {\n        proxy_pass http://127.0.0.1:8080;\n    }\n}")
	b.write(filepath.Join(b.a.ApacheDir, "lawas.conf"), "<VirtualHost 127.0.0.1:8080>\n  DocumentRoot \""+filepath.Join(b.www, "lawas")+"\"\n  SetHandler \"proxy:unix:/x/php-fpm-dev-8.4.sock|fcgi://localhost\"\n</VirtualHost>")
	for name, want := range map[string]string{
		"lawas":  "access error app php",
		"brosur": "access error", "kosong": "access error php", "toko": "access error app php", "blog": "access error app php", "api": "access error",
	} {
		if got := b.kinds(name); got != want {
			t.Errorf("%s: %q, want %q", name, got, want)
		}
	}
	if code, _ := b.get("brosur", "kind=app", admin); code != 404 {
		t.Errorf("a kind it does not have: %d", code)
	}
	if got := b.lines("lawas", "app"); got != "PHP Notice: old" {
		t.Errorf("app log of an Apache site: %q", got)
	}
}

func TestAppLogIsTheNewestOne(t *testing.T) {
	b := newLogBox(t)
	b.php("toko", "toko/public")
	now := time.Now()
	for name, age := range map[string]time.Duration{
		"laravel-2026-12-23.log": 48 * time.Hour, "laravel-2026-12-24.log": time.Hour, "laravel.log": 900 * time.Hour,
		"baru.txt": 0, ".tersembunyi.log": 0, "aneh nama.log": 0,
	} {
		f := b.write("toko/storage/logs/"+name, "isi "+name+"\n")
		if err := os.Chtimes(f, now.Add(-age), now.Add(-age)); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.MkdirAll(filepath.Join(b.www, "toko/storage/logs/folder.log"), 0o755); err != nil {
		t.Fatal(err)
	}
	_, r := b.get("toko", "kind=app", admin)
	if r.File != "storage/logs/laravel-2026-12-24.log" || strings.Join(r.Lines, "") != "isi laravel-2026-12-24.log" {
		t.Fatalf("%s: %q", r.File, r.Lines)
	}
	b.php("blog", "blog")
	b.write("blog/wp-content/debug.log", "satu\ndua\n")
	if got := b.lines("blog", "app"); got != "satu\ndua" {
		t.Fatalf("WordPress: %q", got)
	}
}

// The project controls what is in its folder. A symlink that leaves the project is never read, and the UI is told why.
func TestAppLogNeverLeavesTheProject(t *testing.T) {
	b := newLogBox(t)
	secret := b.write(filepath.Join(b.a.Home, ".ssh/id.log"), "RAHASIA-LUAR\n")
	b.write("lain/storage/logs/laravel.log", "RAHASIA-TETANGGA\n")
	b.write("toko-2/storage/logs/laravel.log", "RAHASIA-NAMA-MIRIP\n")
	for name, make := range map[string]func(){
		"berkas":   func() { b.link(secret, "berkas/storage/logs/laravel.log") },
		"folder":   func() { b.link(filepath.Dir(secret), "folder/storage/logs") },
		"tetangga": func() { b.link("../../../lain/storage/logs/laravel.log", "tetangga/storage/logs/laravel.log") },
		"toko":     func() { b.link("../toko-2/storage", "toko/storage") },
		"wp":       func() { b.link(secret, "wp/wp-content/debug.log") },
		"berantai": func() { b.link("b.log", "berantai/storage/logs/a.log"); b.link(secret, "berantai/storage/logs/b.log") },
		"wp-content": func() {
			b.write(filepath.Join(b.a.Home, "wc/debug.log"), "RAHASIA-WC")
			b.link(filepath.Join(b.a.Home, "wc"), "wp-content/wp-content")
		},
	} {
		root := name + "/public"
		if strings.HasPrefix(name, "wp") {
			root = name
		}
		b.php(name, root)
		make()
		code, r := b.get(name, "kind=app", admin)
		if code != 200 || len(r.Lines) != 0 {
			t.Errorf("%s: %d %q", name, code, r.Lines)
		}
		if got := b.kinds(name); got != "access error app(luar) php" {
			t.Errorf("%s: kinds %q", name, got)
		}
	}
	// A symlink that stays inside the project (deployer-style releases) is read as usual.
	b.php("rilis", "rilis/public")
	b.write("rilis/shared/logs/laravel.log", "di dalam\n")
	b.link("../shared/logs", "rilis/storage/logs")
	if got := b.lines("rilis", "app"); got != "di dalam" {
		t.Errorf("symlink inside the project: %q", got)
	}
}

// The folder is swapped for a symlink after its logs were listed: opening must still not leave the project.
func TestAppLogSwappedForASymlinkIsNotOpened(t *testing.T) {
	b := newLogBox(t)
	b.write(filepath.Join(b.a.Home, "luar/laravel.log"), "RAHASIA")
	b.write("toko/storage/logs/laravel.log", "x")
	dir := filepath.Join(b.www, "toko")
	found := findAppLogs(dir, dir)
	if len(found.files) != 1 {
		t.Fatalf("%+v", found)
	}
	if err := os.RemoveAll(filepath.Join(dir, "storage/logs")); err != nil {
		t.Fatal(err)
	}
	b.link(filepath.Join(b.a.Home, "luar"), "toko/storage/logs")
	if f, _, err := openInside(dir, found.files[0]); err == nil {
		f.Close()
		t.Fatal("opened a log outside the project")
	}
}

func TestAppLogPipeDoesNotHangThePanel(t *testing.T) {
	b := newLogBox(t)
	b.php("toko", "toko/public")
	b.write("toko/storage/logs/.gitignore", "*")
	pipe := filepath.Join(b.www, "toko/storage/logs/laravel.log")
	if err := syscall.Mkfifo(pipe, 0o600); err != nil {
		t.Skip("mkfifo:", err)
	}
	done := make(chan int, 1)
	go func() {
		code, _ := b.get("toko", "kind=app", admin)
		if _, _, err := openInside(filepath.Join(b.www, "toko"), "storage/logs/laravel.log"); err == nil {
			code = -1
		}
		done <- code
	}()
	select {
	case code := <-done:
		if code != 200 {
			t.Fatalf("%d", code)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("waiting on a pipe nobody writes to")
	}
}

// Rotation between listing and opening: a file that is gone is skipped, not reported as an error or as "empty".
func TestAppLogRotatedAwayFallsBackToTheNextOne(t *testing.T) {
	b := newLogBox(t)
	dir := filepath.Join(b.www, "toko")
	b.write("toko/storage/logs/laravel-2026-12-24.log", "masih ada\n")
	lines, file, err := tailFirst(dir, []string{"storage/logs/laravel.log", "storage/logs/laravel-2026-12-24.log"})
	if err != nil || file != "storage/logs/laravel-2026-12-24.log" || strings.Join(lines, "") != "masih ada" {
		t.Fatalf("%q %s %v", lines, file, err)
	}
	if lines, file, err := tailFirst(dir, []string{"storage/logs/laravel.log"}); err != nil || file != "" || len(lines) != 0 {
		t.Fatalf("all gone: %q %s %v", lines, file, err)
	}
}

func TestTailReadsAtMostTheWindow(t *testing.T) {
	f, err := os.CreateTemp(t.TempDir(), "log")
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	row := strings.Repeat("a", 99) + "\n"
	if _, err := f.WriteString("PALING LAMA\n" + strings.Repeat(row, 3*logWindow/len(row)) + "terakhir\n"); err != nil {
		t.Fatal(err)
	}
	fi, _ := f.Stat()
	lines, err := tailOf(f, fi.Size())
	if err != nil {
		t.Fatal(err)
	}
	total := 0
	for _, l := range lines {
		total += len(l) + 1
	}
	if total > logWindow || lines[len(lines)-1] != "terakhir" || len(lines[0]) != 99 {
		t.Fatalf("%d bytes, first %q, last %q", total, lines[0], lines[len(lines)-1])
	}
	// Written to while being read: the limit still holds.
	if _, err := f.WriteString(strings.Repeat(row, 2*logWindow/len(row))); err != nil {
		t.Fatal(err)
	}
	if lines, _ := tailOf(f, fi.Size()); len(lines)*100 > logWindow+100 {
		t.Fatalf("read %d lines, over the limit", len(lines))
	}
	// Emptied by logrotate (copytruncate) after its size was read: the new content shows, not "the log is empty".
	if err := f.Truncate(0); err != nil {
		t.Fatal(err)
	}
	if _, err := f.WriteAt([]byte("sesudah rotasi\n"), 0); err != nil {
		t.Fatal(err)
	}
	if lines, err := tailOf(f, fi.Size()); err != nil || strings.Join(lines, "") != "sesudah rotasi" {
		t.Fatalf("%q %v", lines, err)
	}
}

// Every site on one PHP version shares the pool log. Errors of other sites do not show here, including one whose folder name starts the same.
func TestPHPLogShowsOnlyThisSite(t *testing.T) {
	b := newLogBox(t)
	b.php("toko", "toko/public")
	b.php("toko-2", "toko-2/public")
	b.write(phpLogPath(b.a, "8.4"), strings.Join([]string{
		"[25-Dec-2026 01:00:00 UTC] PHP Warning:  PHP Startup: Unable to load dynamic library 'x.so'",
		"[25-Dec-2026 01:00:01 UTC] PHP Fatal error:  Uncaught Error: satu in " + b.www + "/toko/public/index.php:3",
		"Stack trace:",
		"#0 {main}",
		"  thrown in " + b.www + "/toko/public/index.php on line 3",
		"[25-Dec-2026 01:00:02 UTC] PHP Fatal error:  Uncaught Error: DUA in " + b.www + "/toko-2/public/index.php:3",
		"Stack trace:",
		"#0 {main}",
		"[25-Dec-2026 01:00:03 UTC] PHP Warning:  tiga in " + b.www + "/toko/app/x.php on line 9",
	}, "\n")+"\n")
	got := b.lines("toko", "php")
	if strings.Contains(got, "DUA") || strings.Count(got, "\n") != 5 || !strings.Contains(got, "x.so") || !strings.Contains(got, "#0 {main}") || !strings.Contains(got, "tiga") {
		t.Fatalf("%s", got)
	}
	if got := b.lines("toko-2", "php"); !strings.Contains(got, "DUA") || strings.Contains(got, "tiga") {
		t.Fatalf("%s", got)
	}
}

// App log content goes through the panel's secret filter, plus the forms typical there: JSON context, PHP array dumps, and addresses with a password.
func TestAppLogHidesSecrets(t *testing.T) {
	b := newLogBox(t)
	b.php("toko", "toko/public")
	b.write("toko/storage/logs/laravel.log", strings.Join([]string{
		`[2026-12-25 01:00:00] local.ERROR: gagal masuk {"email":"budi@contoh.example","password":"RAHASIA1","passed":true}`,
		`{"api_key":"RAHASIA2 dua kata","user_token": "RAHASIA3","Authorization":"Basic RAHASIA4"}`,
		`payload "{\"password\":\"RAHASIA5\",\"n\":1}"`,
		`array('db_password' => 'RAHASIA6', 'n' => 1)`,
		`SQLSTATE mysql://toko:RAHASIA7@127.0.0.1/toko`,
		`APP_KEY=base64:RAHASIA8 password: RAHASIA9`,
		`{"password":"pakai \" kutip RAHASIA10"}`,
	}, "\n"))
	got := b.lines("toko", "app")
	if strings.Contains(got, "RAHASIA") {
		t.Fatalf("secret shown:\n%s", got)
	}
	for _, keep := range []string{"gagal masuk", `"passed":true`, `\"n\":1`, "'n' => 1", "mysql://toko:", "127.0.0.1/toko"} {
		if !strings.Contains(got, keep) {
			t.Errorf("%q is gone too:\n%s", keep, got)
		}
	}
}

func TestSecretsAreMaskedBeforeLongLinesAreCut(t *testing.T) {
	b := newLogBox(t)
	b.php("toko", "toko/public")
	filler := strings.Repeat("word ", appWidth)[:appWidth-20] // the limit falls inside the password
	b.write("toko/storage/logs/laravel.log", filler+" mysql://toko:HUSHHUSHHUSH@127.0.0.1/toko\n")
	got := b.lines("toko", "app")
	if !strings.HasPrefix(got, filler) || len(got) > appWidth {
		t.Fatalf("%d bytes, starts with %q", len(got), got[:min(40, len(got))])
	}
	if strings.Contains(got, "HUSH") {
		t.Fatalf("part of the password is shown: %q", got[len(filler):])
	}
}

func TestLogLinesAreReadableText(t *testing.T) {
	b := newLogBox(t)
	b.php("toko", "toko/public")
	long := "SQLSTATE " + strings.Repeat("kolom ", 300) + "di Connection.php:829"
	b.write("toko/storage/logs/laravel.log", "\x1b[32mselesai\x1b[0m\ta\tb\n"+long+"\nputus \xff\xfe akhir\n<script>alert(1)</script>\n")
	_, r := b.get("toko", "kind=app", admin)
	want := []string{"selesai    a    b", long, "putus \uFFFD akhir", "<script>alert(1)</script>"}
	if strings.Join(r.Lines, "|") != strings.Join(want, "|") {
		t.Fatalf("%q", r.Lines)
	}
}

// App logs can hold visitor data: admins only, and through a token only with scope full.
func TestAppLogsAreForAdmins(t *testing.T) {
	b := newLogBox(t)
	b.php("toko", "toko/public")
	b.write("toko/storage/logs/laravel.log", "x\n")
	for _, c := range []struct {
		who  string
		ss   store.Session
		want int
	}{
		{"admin", store.Session{Role: "admin"}, 200},
		{"viewer", store.Session{Role: "viewer"}, 403},
		{"read token", store.Session{Role: "admin", Via: "token", Scope: "read"}, 403},
		{"operate token", store.Session{Role: "admin", Via: "token", Scope: "operate"}, 403},
		{"full token", store.Session{Role: "admin", Via: "token", Scope: "full"}, 200},
		{"full token of a viewer", store.Session{Role: "viewer", Via: "token", Scope: "full"}, 403},
	} {
		for _, kind := range []string{"app", "php"} {
			if code, _ := b.get("toko", "kind="+kind, &c.ss); code != c.want {
				t.Errorf("%s, %s: %d, want %d", c.who, kind, code, c.want)
			}
		}
		code, r := b.get("toko", "kind=access", &c.ss)
		if code != 200 || (len(r.Kinds) == 4) != (c.want == 200) {
			t.Errorf("%s: access log %d, kinds offered %+v", c.who, code, r.Kinds)
		}
	}
}
