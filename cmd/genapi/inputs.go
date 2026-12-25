package main

// The inputs of each route (JSON body and query parameters) are read from its handler through go/ast: the struct core.DecodeJSON fills and the names taken from
// r.URL.Query(). The handler stays the only source; there is no second list to maintain. Which inputs are required cannot be derived, so it is not marked.

import (
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"runtime"
	"slices"
	"strconv"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/apispec"
	"github.com/RafinityDigital/macpanel/internal/core"
)

type pkgDecls struct {
	funcs map[string]*ast.FuncDecl
	types map[string]ast.Expr
}

var (
	pkgs   = map[string]*pkgDecls{}
	jsonRE = regexp.MustCompile(`json:"([^",]+)`)
)

func load(pkg string) *pkgDecls {
	if p := pkgs[pkg]; p != nil {
		return p
	}
	p := &pkgDecls{map[string]*ast.FuncDecl{}, map[string]ast.Expr{}}
	pkgs[pkg] = p
	files, _ := filepath.Glob(filepath.Join("internal", pkg, "*.go"))
	for _, f := range files {
		src, err := os.ReadFile(f)
		if err != nil || strings.HasSuffix(f, "_test.go") {
			continue
		}
		tree, err := parser.ParseFile(token.NewFileSet(), f, src, 0)
		if err != nil {
			continue
		}
		for _, d := range tree.Decls {
			switch x := d.(type) {
			case *ast.FuncDecl:
				if x.Recv == nil && x.Body != nil {
					p.funcs[x.Name.Name] = x
				}
			case *ast.GenDecl:
				for _, sp := range x.Specs {
					if ts, ok := sp.(*ast.TypeSpec); ok {
						p.types[ts.Name.Name] = ts.Type
					}
				}
			}
		}
	}
	return p
}

// fillInputs fills in the Body and Query of every operation from its handler.
func fillInputs(ops []apispec.Op, routes []core.Route) {
	for _, rt := range routes {
		name := runtime.FuncForPC(reflect.ValueOf(rt.H).Pointer()).Name()
		_, rest, ok := strings.Cut(name, "/internal/")
		if !ok {
			continue
		}
		part := strings.Split(rest, ".") // package.Function or package.Function.func1
		i := slices.IndexFunc(ops, func(o apispec.Op) bool { return o.Method == rt.Method && o.Path == rt.Path })
		p := load(part[0])
		if rt.Method == "POST" {
			ops[i].Body = p.body(part[1], map[string]bool{})
		}
		ops[i].Query = p.query(part[1], map[string]bool{})
	}
}

// body looks for the struct that DecodeJSON fills in this function, or in a function of the same package that receives its request.
func (p *pkgDecls) body(fn string, seen map[string]bool) map[string]any {
	fd := p.funcs[fn]
	if fd == nil || seen[fn] {
		return nil
	}
	seen[fn] = true
	vars, target := map[string]ast.Expr{}, ""
	var next []string
	ast.Inspect(fd.Body, func(n ast.Node) bool {
		switch x := n.(type) {
		case *ast.ValueSpec:
			for _, id := range x.Names {
				vars[id.Name] = x.Type
			}
		case *ast.CallExpr:
			switch f := x.Fun.(type) {
			case *ast.SelectorExpr:
				if strings.HasPrefix(f.Sel.Name, "DecodeJSON") && len(x.Args) >= 3 && target == "" {
					if u, ok := x.Args[2].(*ast.UnaryExpr); ok {
						if id, ok := u.X.(*ast.Ident); ok {
							target = id.Name
						}
					}
				}
			case *ast.Ident:
				if takesRequest(x) {
					next = append(next, f.Name)
				}
			}
		}
		return true
	})
	if t := vars[target]; t != nil {
		return p.schema(t)
	}
	for _, f := range next {
		if b := p.body(f, seen); b != nil {
			return b
		}
	}
	return nil
}

func takesRequest(c *ast.CallExpr) bool {
	return slices.ContainsFunc(c.Args, func(a ast.Expr) bool { id, ok := a.(*ast.Ident); return ok && id.Name == "r" })
}

func (p *pkgDecls) schema(e ast.Expr) map[string]any {
	switch x := e.(type) {
	case *ast.StarExpr:
		return p.schema(x.X)
	case *ast.ArrayType:
		return map[string]any{"type": "array", "items": p.schema(x.Elt)}
	case *ast.MapType:
		return map[string]any{"type": "object", "additionalProperties": p.schema(x.Value)}
	case *ast.StructType:
		props := map[string]any{}
		p.fields(x, props)
		return map[string]any{"type": "object", "properties": props, "additionalProperties": false}
	case *ast.Ident:
		switch {
		case x.Name == "string":
			return map[string]any{"type": "string"}
		case x.Name == "bool":
			return map[string]any{"type": "boolean"}
		case strings.HasPrefix(x.Name, "int"), strings.HasPrefix(x.Name, "uint"):
			return map[string]any{"type": "integer"}
		case strings.HasPrefix(x.Name, "float"):
			return map[string]any{"type": "number"}
		}
		if t := p.types[x.Name]; t != nil {
			return p.schema(t)
		}
	}
	return map[string]any{} // any other form (e.g. a type from another package): anything
}

func (p *pkgDecls) fields(st *ast.StructType, props map[string]any) {
	for _, f := range st.Fields.List {
		if len(f.Names) == 0 { // embedded struct: its fields go on the same level
			if id, ok := f.Type.(*ast.Ident); ok {
				if in, ok := p.types[id.Name].(*ast.StructType); ok {
					p.fields(in, props)
				}
			}
			continue
		}
		for _, n := range f.Names {
			key := strings.ToLower(n.Name)
			if f.Tag != nil {
				if m := jsonRE.FindStringSubmatch(f.Tag.Value); m != nil {
					key = m[1]
				}
			}
			if key != "-" {
				props[key] = p.schema(f.Type)
			}
		}
	}
}

// query: the names taken with r.URL.Query().Get("x"), directly or through q := r.URL.Query(). core.PageParams reads three fixed names.
func (p *pkgDecls) query(fn string, seen map[string]bool) []string {
	fd := p.funcs[fn]
	if fd == nil || seen[fn] {
		return nil
	}
	seen[fn] = true
	from, out := map[string]bool{}, []string{}
	isQuery := func(e ast.Expr) bool {
		c, ok := e.(*ast.CallExpr)
		if !ok {
			return false
		}
		s, ok := c.Fun.(*ast.SelectorExpr)
		return ok && s.Sel.Name == "Query" && len(c.Args) == 0
	}
	ast.Inspect(fd.Body, func(n ast.Node) bool {
		switch x := n.(type) {
		case *ast.AssignStmt:
			if id, ok := x.Lhs[0].(*ast.Ident); ok && isQuery(x.Rhs[0]) {
				from[id.Name] = true
			}
		case *ast.CallExpr:
			switch f := x.Fun.(type) {
			case *ast.SelectorExpr:
				id, _ := f.X.(*ast.Ident)
				if f.Sel.Name == "PageParams" {
					out = append(out, "limit", "cursor", "q")
				} else if f.Sel.Name == "Get" && len(x.Args) == 1 && (isQuery(f.X) || id != nil && from[id.Name]) {
					if lit, ok := x.Args[0].(*ast.BasicLit); ok {
						s, _ := strconv.Unquote(lit.Value)
						out = append(out, s)
					}
				}
			case *ast.Ident:
				if takesRequest(x) {
					out = append(out, p.query(f.Name, seen)...)
				}
			}
		}
		return true
	})
	slices.Sort(out)
	return slices.Compact(out)
}
