package core

import (
	"encoding/json"
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"testing"
)

// Guard for the translation of server error messages. Every message that can reach the client through WriteError (a literal, a concatenation "text " + x,
// fmt.Sprintf, a variable set to a literal, or the result of a validation function) must be registered in ErrTexts, and so must every errors.New/fmt.Errorf in
// internal/ (err.Error() is often passed on to the client as it is). A new message without a code makes this test fail; the UI then demands the en translation
// through i18n.test.ts (`make gen-api` creates the err.* keys for id).

// errSinks: functions that pass their Nth argument (counted from 0) to the client as an error message.
// bad/fail: pieces of the reason why an nginx config is rejected, joined to "baris N: directive: reason".
var errSinks = map[string]int{"WriteError": 2, "LabJSON": 4, "pass": 2, "labError": 1, "bad": 1, "fail": 0}

// errStructs: error types that carry the message in the field at position N.
var errStructs = map[string]int{"applyErr": 0}

// errSkipDirs: packages whose errors are never sent to the client (generators, internal cryptography, test utilities, and a process of its own that the panel only
// hears a code of).
var errSkipDirs = map[string]bool{"inspect": true, "apispec": true, "crypto": true, "testenv": true, "archtest": true}

// errPassthrough: places that deliberately pass on lab/OS output as it is (file relative to internal/ + function). That text has no fixed shape; the UI shows
// it without a translation.
var errPassthrough = map[string]string{
	"core/runner.go:LabSecret":           "keluaran lab (sudah disamarkan) apa adanya",
	"deploy/deploy.go:DeployInfoHandler": "pesan macpanel deploy info apa adanya, atau literal cadangan",
	"deploy/source.go:labMsg":            "pesan macpanel deploy host dan macpanel laravel status apa adanya; pemanggilnya punya literal cadangan",
	"backup/restore.go:RestoreShow":      "alasan dari macpanel restore show, sudah dalam bahasa UI lewat --lang",
	"sites/preview.go:labWhy":            "alasan dari macpanel preview (sudah disamarkan) apa adanya; pemanggilnya punya literal cadangan",
	"databases/login.go:loginWhy":        "alasan dari macpanel db login apa adanya, atau literal cadangan bila ada yang disamarkan",
	"backup/extra.go:labSays":            "alasan dari macpanel backup folders (sudah disamarkan) apa adanya, atau literal cadangan",
	"system/sys.go:SysFolder":            "alasan dari macpanel sys folder (sudah disamarkan) apa adanya, atau literal cadangan",
	"core/guard.go:LabWhy":               "alasan dari macpanel waf (sudah disamarkan) apa adanya; pemanggilnya punya literal cadangan",
	"system/drives.go:labMessage":        "alasan penolakan dari macpanel sys drive check (sudah disamarkan) apa adanya",
}

type errSite struct{ file, fn string }

func (s errSite) String() string { return s.file + ":" + s.fn }

type errScan struct {
	t       *testing.T
	root    string
	fset    *token.FileSet
	funcs   map[string]map[string]*ast.FuncDecl // dir -> name -> declaration
	shapes  map[string]bool                     // catalog shapes ({x} -> {})
	exact   map[string]bool
	missing map[string][]string // shapes not registered yet -> locations
	dyn     map[string]string   // location without a fixed shape -> expression
	usedPT  map[string]bool
	seen    map[string]bool // all message shapes found in the source
}

var (
	verbRE  = regexp.MustCompile(`%[-+# 0-9.]*[a-zA-Z]`)
	shapeRE = regexp.MustCompile(`\{\w+\}`)
)

func catalogShape(m string) string { return shapeRE.ReplaceAllString(m, "{}") }

func fmtShape(f string) string {
	s := verbRE.ReplaceAllString(strings.ReplaceAll(f, "%%", "\x00"), "{}")
	return strings.ReplaceAll(s, "\x00", "%")
}

func strLit(e ast.Expr) (string, bool) {
	bl, ok := e.(*ast.BasicLit)
	if !ok || bl.Kind != token.STRING {
		return "", false
	}
	s, err := strconv.Unquote(bl.Value)
	return s, err == nil
}

func callName(c *ast.CallExpr) string {
	switch f := c.Fun.(type) {
	case *ast.Ident:
		return f.Name
	case *ast.SelectorExpr:
		return f.Sel.Name
	}
	return ""
}

func isPkgCall(c *ast.CallExpr, pkg, name string) bool {
	s, ok := c.Fun.(*ast.SelectorExpr)
	if !ok || s.Sel.Name != name {
		return false
	}
	id, ok := s.X.(*ast.Ident)
	return ok && id.Name == pkg
}

// shape turns a text expression into a shape with {} for the parts that change; ok=false when there is no fixed part.
func shape(e ast.Expr) (string, bool) {
	switch x := e.(type) {
	case *ast.BasicLit:
		return strLit(x)
	case *ast.ParenExpr:
		return shape(x.X)
	case *ast.BinaryExpr:
		if x.Op != token.ADD {
			return "", false
		}
		l, lok := shape(x.X)
		r, rok := shape(x.Y)
		if !lok {
			l = "{}"
		}
		if !rok {
			r = "{}"
		}
		return l + r, lok || rok
	case *ast.CallExpr:
		if (isPkgCall(x, "fmt", "Sprintf") || isPkgCall(x, "fmt", "Errorf")) && len(x.Args) > 0 {
			if f, ok := strLit(x.Args[0]); ok {
				return fmtShape(f), true
			}
		}
	}
	return "", false
}

func (s *errScan) need(sh string, exact bool, where string) {
	if sh == "" {
		return
	}
	s.seen[sh] = true
	if exact && s.exact[sh] {
		return
	}
	if !exact && (s.shapes[sh] || (!strings.Contains(sh, "{}") && s.exact[sh])) {
		return
	}
	s.missing[sh] = append(s.missing[sh], where)
}

func paramOf(fn *ast.FuncDecl, name string) bool {
	for _, f := range fn.Type.Params.List {
		for _, n := range f.Names {
			if n.Name == name {
				return true
			}
		}
	}
	return false
}

// check examines one message expression inside the function fn (in file, package dir).
func (s *errScan) check(e ast.Expr, fn *ast.FuncDecl, dir, file string, depth int) {
	where := errSite{file, fn.Name.Name}.String()
	if depth > 4 {
		s.dyn[where] = "terlalu dalam"
		return
	}
	if lit, ok := strLit(e); ok {
		s.need(lit, true, where)
		return
	}
	if sh, ok := shape(e); ok {
		s.need(sh, false, where)
		return
	}
	switch x := e.(type) {
	case *ast.ParenExpr:
		s.check(x.X, fn, dir, file, depth)
		return
	case *ast.IndexExpr: // map[int]string{...}[code]
		if cl, ok := x.X.(*ast.CompositeLit); ok {
			for _, el := range cl.Elts {
				if kv, ok := el.(*ast.KeyValueExpr); ok {
					s.check(kv.Value, fn, dir, file, depth+1)
				}
			}
			return
		}
	case *ast.CallExpr:
		name := callName(x)
		if name == "Error" && len(x.Args) == 0 {
			return // a Go error: it comes from errors.New/fmt.Errorf (checked globally) or from the OS/lab (as it is)
		}
		if _, ok := errSinks[name]; ok {
			return // the argument of a sink is checked where that sink is called
		}
		if s.results(x, 0, dir, file, depth) {
			return
		}
	case *ast.Ident:
		if _, sink := errSinks[fn.Name.Name]; sink && paramOf(fn, x.Name) {
			return
		}
		if s.ident(x.Name, fn, dir, file, depth) {
			return
		}
	}
	if _, ok := errPassthrough[where]; ok {
		s.usedPT[where] = true
		return
	}
	s.dyn[where] = fmt.Sprintf("%T", e)
}

// ident checks every assignment to the variable name in fn. false when none is found.
func (s *errScan) ident(name string, fn *ast.FuncDecl, dir, file string, depth int) bool {
	found := false
	ast.Inspect(fn.Body, func(n ast.Node) bool {
		switch a := n.(type) {
		case *ast.FuncLit:
			return false
		case *ast.AssignStmt:
			for i, l := range a.Lhs {
				id, ok := l.(*ast.Ident)
				if !ok || id.Name != name {
					continue
				}
				found = true
				if len(a.Rhs) == len(a.Lhs) {
					s.check(a.Rhs[i], fn, dir, file, depth+1)
				} else if c, ok := a.Rhs[0].(*ast.CallExpr); ok && !s.results(c, i, dir, file, depth+1) {
					s.dynAt(fn, file, "hasil fungsi tak dikenal untuk "+name)
				}
			}
		case *ast.ValueSpec:
			for i, n := range a.Names {
				if n.Name == name && i < len(a.Values) {
					found = true
					s.check(a.Values[i], fn, dir, file, depth+1)
				}
			}
		}
		return true
	})
	return found
}

func (s *errScan) dynAt(fn *ast.FuncDecl, file, why string) {
	where := errSite{file, fn.Name.Name}.String()
	if _, ok := errPassthrough[where]; ok {
		s.usedPT[where] = true
		return
	}
	s.dyn[where] = why
}

// results checks result number idx of the function that c calls (looked up in the same package, then in core).
func (s *errScan) results(c *ast.CallExpr, idx int, dir, file string, depth int) bool {
	name := callName(c)
	if name == "Error" {
		return true
	}
	if _, ok := errSinks[name]; ok {
		return true
	}
	if name == "CutName" || name == "LastRefusal" {
		return false // the words of lab itself: the function that asks for them has to be in errPassthrough
	}
	fd := s.funcs[dir][name]
	fdir := dir
	if fd == nil {
		fd, fdir = s.funcs["core"][name], "core"
	}
	if fd == nil || fd.Body == nil {
		return false
	}
	ffile := s.fileOf(fd)
	ast.Inspect(fd.Body, func(n ast.Node) bool {
		switch r := n.(type) {
		case *ast.FuncLit:
			return false
		case *ast.ReturnStmt:
			if idx >= len(r.Results) {
				return true
			}
			e := r.Results[idx]
			if lit, ok := strLit(e); ok && lit == "" {
				return true
			}
			if id, ok := e.(*ast.Ident); ok && (id.Name == "nil" || id.Name == "err") {
				return true
			}
			if fd.Type.Results != nil && isErrorResult(fd, idx) {
				return true // an error: errors.New/fmt.Errorf are already checked globally
			}
			s.check(e, fd, fdir, ffile, depth+1)
		}
		return true
	})
	return true
}

func isErrorResult(fd *ast.FuncDecl, idx int) bool {
	i := 0
	for _, f := range fd.Type.Results.List {
		n := len(f.Names)
		if n == 0 {
			n = 1
		}
		for k := 0; k < n; k++ {
			if i == idx {
				id, ok := f.Type.(*ast.Ident)
				return ok && id.Name == "error"
			}
			i++
		}
	}
	return false
}

func (s *errScan) fileOf(fd *ast.FuncDecl) string {
	p := s.fset.Position(fd.Pos()).Filename
	rel, _ := filepath.Rel(s.root, p)
	return filepath.ToSlash(rel)
}

func scanErrTexts(t *testing.T) *errScan {
	t.Helper()
	s := &errScan{t: t, root: "..", fset: token.NewFileSet(), funcs: map[string]map[string]*ast.FuncDecl{},
		shapes: map[string]bool{}, exact: map[string]bool{}, missing: map[string][]string{}, dyn: map[string]string{}, usedPT: map[string]bool{}, seen: map[string]bool{}}
	for _, e := range ErrTexts {
		if strings.Contains(e.Msg, "{") && shapeRE.MatchString(e.Msg) {
			s.shapes[catalogShape(e.Msg)] = true
		} else {
			s.exact[e.Msg] = true
		}
	}
	type pf struct {
		dir, file string
		f         *ast.File
	}
	var files []pf
	err := filepath.Walk(s.root, func(p string, info os.FileInfo, err error) error {
		if err != nil {
			return err
		}
		if !strings.HasSuffix(p, ".go") || strings.HasSuffix(p, "_test.go") {
			return nil
		}
		rel, _ := filepath.Rel(s.root, p)
		rel = filepath.ToSlash(rel)
		dir := strings.SplitN(rel, "/", 2)[0]
		f, err := parser.ParseFile(s.fset, p, nil, 0)
		if err != nil {
			return err
		}
		files = append(files, pf{dir, rel, f})
		if s.funcs[dir] == nil {
			s.funcs[dir] = map[string]*ast.FuncDecl{}
		}
		for _, d := range f.Decls {
			if fd, ok := d.(*ast.FuncDecl); ok {
				s.funcs[dir][fd.Name.Name] = fd
			}
		}
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	for _, x := range files {
		if errSkipDirs[x.dir] {
			continue
		}
		var cur *ast.FuncDecl
		for _, d := range x.f.Decls {
			fd, isFn := d.(*ast.FuncDecl)
			if isFn {
				cur = fd
			}
			ast.Inspect(d, func(n ast.Node) bool {
				switch c := n.(type) {
				case *ast.CallExpr:
					if isPkgCall(c, "errors", "New") || isPkgCall(c, "fmt", "Errorf") {
						src := ast.Expr(c)
						if isPkgCall(c, "errors", "New") && len(c.Args) == 1 {
							src = c.Args[0]
						}
						if sh, ok := shape(src); ok {
							s.need(sh, !strings.Contains(sh, "{}"), x.file)
						}
						return true
					}
					idx, ok := errSinks[callName(c)]
					if !ok || len(c.Args) <= idx || cur == nil || !isFn {
						return true
					}
					s.check(c.Args[idx], cur, x.dir, x.file, 0)
				case *ast.CompositeLit:
					if id, ok := c.Type.(*ast.Ident); ok && isFn {
						if i, ok := errStructs[id.Name]; ok && i < len(c.Elts) {
							s.check(c.Elts[i], cur, x.dir, x.file, 0)
						}
					}
				}
				return true
			})
		}
	}
	return s
}

func TestErrTextsCoverWriteError(t *testing.T) {
	s := scanErrTexts(t)
	if p := os.Getenv("ERRTEXT_DUMP"); p != "" { // helps when adding many messages at once
		b, _ := json.MarshalIndent(map[string]any{"missing": s.missing, "dyn": s.dyn}, "", " ")
		_ = os.WriteFile(p, b, 0o644)
	}
	var keys []string
	for k := range s.missing {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	for _, k := range keys {
		t.Errorf("error message not registered in ErrTexts (%s): %q", strings.Join(s.missing[k], ", "), k)
	}
	for w, why := range s.dyn {
		t.Errorf("dynamic error message without a fixed shape in %s (%s): register its pattern or add it to errPassthrough with a reason", w, why)
	}
	for w := range errPassthrough {
		if !s.usedPT[w] {
			t.Errorf("errPassthrough %s is no longer used; remove it", w)
		}
	}
	// Entries that no longer appear in the Go code must be removed (unless they come from the lab CLI, e.g. offsite/Docker/disk errors). In the CLI source, an
	// f-string expression {anything} counts as a placeholder, and literals continued across lines are joined.
	py := cliSources(t)
	pyShape := cliShape(py)
	for _, e := range ErrTexts {
		if !s.seen[catalogShape(e.Msg)] && !strings.Contains(py, e.Msg) && !strings.Contains(pyShape, catalogShape(e.Msg)) {
			t.Errorf("ErrTexts entry is used neither in the Go code nor in the CLI: %s %q", e.Code, e.Msg)
		}
	}
}

var (
	pyJoinRE = regexp.MustCompile(`"\s*\n\s*[rbfu]*"`) // "a "\n    f"b" -> "a b"
	pyExprRE = regexp.MustCompile(`\{[^{}\n]*\}`)
)

// cliShape: the Python source with continued literals joined and every {expression} turned into {}, comparable with catalogShape.
func cliShape(py string) string {
	return pyExprRE.ReplaceAllString(pyJoinRE.ReplaceAllString(py, ""), "{}")
}

func cliSources(t *testing.T) string {
	t.Helper()
	var b strings.Builder
	_ = filepath.Walk("../../cli/labcli", func(p string, info os.FileInfo, err error) error {
		if err == nil && strings.HasSuffix(p, ".py") {
			if data, err := os.ReadFile(p); err == nil {
				b.Write(data)
			}
		}
		return nil
	})
	if b.Len() == 0 {
		t.Fatal("cannot read the CLI source")
	}
	return b.String()
}

func TestErrTextsCatalogShape(t *testing.T) {
	codeRE := regexp.MustCompile(`^err\.[a-z0-9]+\.[a-z0-9_]+$`)
	codes, msgs := map[string]bool{}, map[string]bool{}
	for _, e := range ErrTexts {
		if !codeRE.MatchString(e.Code) {
			t.Errorf("the code does not match the pattern err.<area>.<slug>: %q", e.Code)
		}
		if codes[e.Code] {
			t.Errorf("duplicate code: %s", e.Code)
		}
		if msgs[e.Msg] {
			t.Errorf("duplicate message: %q", e.Msg)
		}
		codes[e.Code], msgs[e.Msg] = true, true
		if fixed := strings.TrimSpace(shapeRE.ReplaceAllString(e.Msg, "")); len(fixed) < 3 {
			t.Errorf("a pattern without a fixed part would match anything: %q", e.Msg)
		}
	}
}

func TestErrCodeMatchesExactAndPattern(t *testing.T) {
	c, args := ErrCode("versi tidak valid")
	if c == "" || args != nil {
		t.Fatalf("exact message: %q %v", c, args)
	}
	c, args = ErrCode("pengaturan tidak didukung: max_connections")
	if c == "" || args["key"] != "max_connections" {
		t.Fatalf("pattern: %q %v", c, args)
	}
	if c, _ := ErrCode("pesan yang tidak pernah ada"); c != "" {
		t.Fatalf("an unknown message got the code %q", c)
	}
	b := ErrBody("pesan yang tidak pernah ada")
	if _, ok := b["code"]; ok || b["error"] != "pesan yang tidak pernah ada" {
		t.Fatalf("body of an unknown error: %v", b)
	}
}
