// Package apispec derives the OpenAPI specification and the TypeScript path types from the Go route table (a single source of truth). The output is
// deterministic (sorted), so that it can be compared byte by byte in the `make check` gate.
//
// What it covers: path, method, access level, path and query parameters, JSON fields, and whether an API token may call the route. cmd/genapi reads fields and
// query parameters from the structs in the handlers. NOT covered: which fields are required (checked in the handler body) and the response schema: handlers
// write dynamic maps. The response types are still written on the UI side.
package apispec

import (
	"bytes"
	"encoding/json"
	"fmt"
	"regexp"
	"sort"
	"strings"

	"github.com/RafinityDigital/macpanel/internal/core"
	"github.com/RafinityDigital/macpanel/internal/store"
)

var param = regexp.MustCompile(`\{([a-zA-Z_][a-zA-Z0-9_]*)\}`)

// Op is one operation (method + path) with the metadata that matters to clients.
type Op struct {
	Method string
	Path   string
	Level  string
	Token  bool   // may be called with an API token
	Scope  string // lowest token scope: read, operate, full; empty when closed to tokens
	Only   []string
	Params []string
	Query  []string       // query parameters that the handler reads
	Body   map[string]any // schema of the JSON fields; nil when the route does not read JSON
}

func levelName(l core.Level) string {
	switch l {
	case core.Public:
		return "public"
	case core.Pwd:
		return "password"
	case core.Full:
		return "full"
	case core.Any:
		return "any"
	}
	return fmt.Sprintf("level%d", int(l))
}

// Ops turns the route table into a sorted list of operations. It fails on a duplicate route (same method+path) or an unknown method.
func Ops(routes []core.Route) ([]Op, error) {
	seen := map[string]bool{}
	var out []Op
	for _, r := range routes {
		if r.Method != "GET" && r.Method != "POST" {
			return nil, fmt.Errorf("the generator does not know method %q of %s", r.Method, r.Path)
		}
		if !strings.HasPrefix(r.Path, "/") {
			return nil, fmt.Errorf("path %q harus diawali /", r.Path)
		}
		key := r.Method + " " + r.Path
		if seen[key] {
			return nil, fmt.Errorf("rute ganda: %s", key)
		}
		seen[key] = true
		var ps []string
		for _, m := range param.FindAllStringSubmatch(r.Path, -1) {
			ps = append(ps, m[1])
		}
		scope, only := core.TokenScope(r.Method, r.Path)
		out = append(out, Op{Method: r.Method, Path: r.Path, Level: levelName(r.Level), Token: scope != "", Scope: scope, Only: only, Params: ps})
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Path != out[j].Path {
			return out[i].Path < out[j].Path
		}
		return out[i].Method < out[j].Method
	})
	return out, nil
}

// OperationID is unique and stable, e.g. "get_api_sites_name_settings".
func OperationID(o Op) string {
	p := param.ReplaceAllString(o.Path, "$1")
	p = regexp.MustCompile(`[^a-zA-Z0-9]+`).ReplaceAllString(p, "_")
	return strings.ToLower(o.Method) + "_" + strings.Trim(strings.ToLower(p), "_")
}

// OpenAPI builds the OpenAPI 3.1 document (indented JSON, ending with a newline).
func OpenAPI(ops []Op) ([]byte, error) {
	paths := map[string]map[string]any{}
	for _, o := range ops {
		item := paths[o.Path]
		if item == nil {
			item = map[string]any{}
			paths[o.Path] = item
		}
		op := map[string]any{
			"operationId": OperationID(o),
			"x-level":     o.Level,
			"x-token":     o.Token,
			"responses":   map[string]any{"200": map[string]any{"description": "OK"}},
		}
		if o.Level == "full" && o.Scope != "" {
			op["x-token-scope"] = o.Scope
			if len(o.Only) > 0 {
				op["x-token-scope-actions"] = o.Only // the other actions on this route need "full"
			}
		}
		var ps []map[string]any
		for _, n := range o.Params {
			ps = append(ps, map[string]any{"name": n, "in": "path", "required": true, "schema": map[string]any{"type": "string"}})
		}
		for _, n := range o.Query {
			ps = append(ps, map[string]any{"name": n, "in": "query", "schema": map[string]any{"type": "string"}})
		}
		if len(ps) > 0 {
			op["parameters"] = ps
		}
		if o.Body != nil {
			op["requestBody"] = map[string]any{"required": true, "content": map[string]any{"application/json": map[string]any{"schema": o.Body}}}
		} else if strings.HasSuffix(o.Path, "/upload") {
			op["requestBody"] = map[string]any{"required": true, "content": map[string]any{"application/octet-stream": map[string]any{}}}
		}
		item[strings.ToLower(o.Method)] = op
	}
	doc := map[string]any{
		"openapi": "3.1.0",
		"info": map[string]any{
			"title":       "MacPanel API",
			"version":     "1",
			"description": "Generated from the Go route table (cmd/genapi): paths, methods, parameters, JSON fields, access level (x-level), and whether an API token may use it (x-token). Required fields are not marked and the responses have no schema. An error is always {error, code, args}; a background action answers 202 with {job, status}, follow it at /api/jobs/{id}.",
		},
		"paths": paths,
	}
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetIndent("", "  ")
	enc.SetEscapeHTML(false)
	if err := enc.Encode(doc); err != nil {
		return nil, err
	}
	return buf.Bytes(), nil // encoding/json sorts map keys, so the output is deterministic
}

// tsPath turns "/api/sites/{name}/ssl" into the template literal type "`/api/sites/${string}/ssl`".
func tsPath(p string) string {
	if !strings.Contains(p, "{") {
		return fmt.Sprintf("%q", p)
	}
	return "`" + param.ReplaceAllLiteralString(p, "${string}") + "`"
}

func union(ops []Op, method string) string {
	var parts []string
	for _, o := range ops {
		if o.Method == method {
			parts = append(parts, "  | "+tsPath(o.Path))
		}
	}
	if len(parts) == 0 {
		return "never"
	}
	return "\n" + strings.Join(parts, "\n")
}

// TypeScript builds api.gen.ts: the types of the valid paths per method, so that a typo in a path fails at compile time.
func TypeScript(ops []Op) []byte {
	var b strings.Builder
	b.WriteString("// GENERATED by cmd/genapi from the Go route table (internal/server). Do not edit; run: make gen-api\n")
	b.WriteString("// The valid paths per method. The responses have no schema (see internal/apispec).\n\n")
	b.WriteString("export type GetPath =" + union(ops, "GET") + ";\n\n")
	b.WriteString("export type PostPath =" + union(ops, "POST") + ";\n\n")
	b.WriteString("/** A GET path with an optional query string (such as ?limit=25). */\nexport type GetUrl = GetPath | `${GetPath}?${string}`;\nexport type PostUrl = PostPath | `${PostPath}?${string}`;\n\n")
	rights := make([]string, len(store.AllRights))
	for i, r := range store.AllRights {
		rights[i] = fmt.Sprintf("%q", r)
	}
	b.WriteString("/** What a role can allow (AllRights in internal/store/roles.go). */\nexport type RoleRight = " + strings.Join(rights, " | ") + ";\n\n")
	b.WriteString("/** Routes that an API token cannot call, only a person who is signed in. */\nexport const TOKEN_BLOCKED: readonly string[] = [\n")
	for _, o := range ops {
		if !o.Token {
			fmt.Fprintf(&b, "  %q,\n", o.Method+" "+o.Path)
		}
	}
	b.WriteString("];\n")
	return []byte(b.String())
}
