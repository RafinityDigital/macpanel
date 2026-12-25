package core

import (
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"testing"
)

// Penjaga judul job: setiap nama aksi yang dicatat sebagai job (Record, StartAsync, RunSudo, ...) harus punya kunci
// job.<aksi> di kamus id dan en (ui/src/i18n/locales), supaya halaman Aktivitas/Proses tidak menampilkan nama mentah.

type jobSink struct {
	idx    int
	prefix string // awalan yang ditambahkan fungsi itu sendiri (sudoAction: "warp_"+act)
}

var jobSinks = map[string]jobSink{
	"Record": {3, ""}, "StartAsync": {2, ""}, "StartAsyncThen": {2, ""}, "StartAsyncLimit": {2, ""}, "AddJob": {1, ""},
	"RunSudo": {3, ""}, "runSudo": {4, ""}, "sudoAction": {4, "warp_"}, "simple": {5, ""}, "setOnOff": {4, ""},
}

// jobExpand: aksi yang dirangkai dari awalan + nilai rute; setiap awalan di kode harus terdaftar di sini, dan setiap
// hasil rangkaian wajib punya kunci. Awalan baru tanpa daftar membuat tes gagal.
var jobExpand = map[string][]string{
	"catalog_source_":    {"sync", "remove"},
	"docker_":            {"start", "stop", "restart", "remove"},
	"docker_compose_":    {"up", "down"},
	"drive_":             {"mount", "unmount", "eject"},
	"ext_":               {"install", "remove", "enable", "disable"},
	"composer_":          {"install", "update"},
	"service_":           {"start", "stop", "restart"},
	"service_autostart_": {"on", "off"},
	"install_":           {"laravel", "wordpress", "go", "python", "nextjs"},
	"site_":              {"enable", "disable"},
	"folder_":            {"restore", "purge"},
	"egress_":            {"start", "stop", "remove", "use", "test", "refresh"},
	"egress_server_":     {"add", "rename", "remove"},
	"warp_":              {"install", "uninstall"},
	"tun_":               {"trial", "keep", "off"},
}

func dictKeys(t *testing.T, lang string) map[string]bool {
	t.Helper()
	root := "../../ui/src/i18n/locales/"
	files, _ := filepath.Glob(root + "parts/*." + lang + ".ts")
	files = append(files, root+lang+".ts")
	keyRE := regexp.MustCompile(`(?m)^\s*"([^"]+)":`)
	out := map[string]bool{}
	for _, f := range files {
		b, err := os.ReadFile(f)
		if err != nil {
			t.Fatal(err)
		}
		for _, m := range keyRE.FindAllStringSubmatch(string(b), -1) {
			out[m[1]] = true
		}
	}
	if len(out) < 100 {
		t.Fatalf("kamus %s tidak terbaca", lang)
	}
	return out
}

// jobActions mengumpulkan nama aksi literal dan awalan dinamis dari semua pemanggilan sink.
func jobActions(t *testing.T) (map[string][]string, map[string][]string) {
	t.Helper()
	lits, prefixes := map[string][]string{}, map[string][]string{}
	fset := token.NewFileSet()
	err := filepath.Walk("..", func(p string, info os.FileInfo, err error) error {
		if err != nil || !strings.HasSuffix(p, ".go") || strings.HasSuffix(p, "_test.go") || strings.Contains(p, "testenv") {
			return err
		}
		f, err := parser.ParseFile(fset, p, nil, 0)
		if err != nil {
			return err
		}
		for _, d := range f.Decls {
			fd, ok := d.(*ast.FuncDecl)
			if !ok || fd.Body == nil {
				continue
			}
			ast.Inspect(fd.Body, func(n ast.Node) bool {
				c, ok := n.(*ast.CallExpr)
				if !ok {
					return true
				}
				sk, ok := jobSinks[callName(c)]
				if !ok || len(c.Args) <= sk.idx {
					return true
				}
				where := fset.Position(c.Pos()).String()
				e := c.Args[sk.idx]
				if lit, ok := strLit(e); ok {
					lits[sk.prefix+strings.TrimSpace(lit)] = append(lits[sk.prefix+strings.TrimSpace(lit)], where)
					return true
				}
				if b, ok := e.(*ast.BinaryExpr); ok && b.Op == token.ADD {
					for b2, ok := b.X.(*ast.BinaryExpr); ok && b2.Op == token.ADD; b2, ok = b.X.(*ast.BinaryExpr) {
						b = b2
					}
					if lit, ok := strLit(b.X); ok {
						if strings.HasSuffix(lit, "_") {
							prefixes[lit] = append(prefixes[lit], where)
						} else {
							lits[strings.TrimSpace(lit)] = append(lits[strings.TrimSpace(lit)], where)
						}
						return true
					}
					if id, ok := b.X.(*ast.Ident); ok && paramOf(fd, id.Name) {
						return true // diteruskan dari parameter: pemanggil fungsi ini diperiksa
					}
					if id, ok := b.X.(*ast.Ident); ok && id.Name == "k" {
						if y, ok := strLit(b.Y); ok { // tasks: k + "_add"
							prefixes["worker"+y] = append(prefixes["worker"+y], where)
							return true
						}
					}
				}
				if id, ok := e.(*ast.Ident); ok && (paramOf(fd, id.Name) || id.Name == "action" || id.Name == "kind") {
					return true // variabel lokal yang diisi literal (firewall action, docker kind) diperiksa lewat jobLiteralVars
				}
				t.Errorf("%s: nama aksi job tidak bisa dibaca tes (%T); pakai literal atau daftarkan polanya", where, e)
				return true
			})
		}
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	return lits, prefixes
}

// jobLiteralVars: aksi yang dipilih lewat variabel lokal berisi literal.
var jobLiteralVars = []string{"firewall_block", "firewall_unblock", "docker_app_remove", "docker_app_remove_data"}

func TestJobActionsHaveLabels(t *testing.T) {
	lits, prefixes := jobActions(t)
	want := map[string]bool{}
	for a := range lits {
		want[a] = true
	}
	for _, a := range jobLiteralVars {
		want[a] = true
	}
	for p := range prefixes {
		if strings.HasPrefix(p, "worker_") {
			for _, k := range []string{"worker", "job"} {
				want[k+strings.TrimPrefix(p, "worker")] = true
			}
			continue
		}
		suf, ok := jobExpand[p]
		if !ok {
			t.Errorf("awalan aksi job %q (%s) belum ada di jobExpand", p, strings.Join(prefixes[p], ", "))
			continue
		}
		for _, s := range suf {
			want[p+s] = true
		}
	}
	if len(want) < 80 {
		t.Fatalf("hanya %d aksi ditemukan; pemindai rusak?", len(want))
	}
	var names []string
	for a := range want {
		names = append(names, a)
	}
	sort.Strings(names)
	for _, lang := range []string{"id", "en"} {
		keys := dictKeys(t, lang)
		for _, a := range names {
			if !keys["job."+a] {
				t.Errorf("%s: kunci job.%s belum ada (judul job tampil mentah)", lang, a)
			}
		}
		for _, s := range []string{"antre", "berjalan", "ok", "gagal", "timeout", "terputus", "sebagian"} {
			if !keys["job.status."+s] {
				t.Errorf("%s: kunci job.status.%s belum ada", lang, s)
			}
		}
	}
}
