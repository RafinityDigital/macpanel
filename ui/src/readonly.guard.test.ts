// Guard for the read-only account. Everything without a mark is locked for a viewer (readonly.ts), so the one possible mistake is a mark on a control that
// changes something. This follows the handlers of every marked control through functions, props and imports, and fails when they reach a route that the
// server refuses to a viewer. The list of what a viewer may write is read from the Go code, not repeated here.
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, normalize } from "node:path";
import { parseAst } from "vite";
import { describe, expect, it } from "vitest";

type Node = { type: string; start: number; end: number; [k: string]: any };
/** One declared name: where it is visible, and its value. `prop` = "Component.prop"; neither = a plain parameter, which says nothing. */
interface Decl { from: number; to: number; init?: Node; prop?: string }
interface Src { rel: string; text: string; body: Node[]; decls: Map<string, Decl[]>; imports: Map<string, { from: string; name: string }> }

const walk = (d: string): string[] => readdirSync(d).flatMap((n) => (statSync(join(d, n)).isDirectory() ? (n === "i18n" ? [] : walk(join(d, n))) : /\.tsx?$/.test(n) && !/\.test\.|testkit|api\.gen/.test(n) ? [join(d, n)] : []));

const kids = (n: Node): Node[] => Object.entries(n).flatMap(([k, v]) => (k === "type" ? [] : Array.isArray(v) ? v.filter((x) => x && typeof x === "object") : v && typeof v === "object" && "type" in v ? [v] : []));
const each = (n: Node, f: (n: Node, up: Node[]) => void, up: Node[] = []) => {
  f(n, up);
  for (const k of kids(n)) each(k, f, [...up, n]);
};
const namesIn = (p: Node | null): string[] => (!p ? [] : p.type === "Identifier" ? [p.name] : p.type === "ObjectPattern" ? p.properties.flatMap((x: Node) => namesIn(x.type === "RestElement" ? x.argument : x.value)) : p.type === "ArrayPattern" ? p.elements.flatMap(namesIn) : p.type === "AssignmentPattern" ? namesIn(p.left) : []);

function load(rel: string, text = readFileSync(rel, "utf8")): Src {
  const s: Src = { rel, text, body: parseAst(text, { lang: rel.endsWith("x") ? "tsx" : "ts" }).body as unknown as Node[], decls: new Map(), imports: new Map() };
  const add = (k: string, at: Node | undefined, d: Omit<Decl, "from" | "to">) => s.decls.set(k, [...(s.decls.get(k) ?? []), { from: at?.start ?? 0, to: at?.end ?? text.length, ...d }]);
  for (const b of s.body)
    each(b, (n, up) => {
      const scope = up.filter((u) => /Function|BlockStatement|^For/.test(u.type)).pop();
      if (n.type === "VariableDeclarator") for (const k of namesIn(n.id)) add(k, scope, { init: n.init ?? undefined });
      if (n.type === "FunctionDeclaration" && n.id) add(n.id.name, scope, { init: n.body });
      if (/Function/.test(n.type) && Array.isArray(n.params))
        n.params.forEach((p: Node, i: number) => {
          // The props of a component, `{ onClose, value }`: their value is at the places that use the component.
          const props = i === 0 && p.type === "ObjectPattern" && /^[A-Z]/.test(n.id?.name ?? "") ? p.properties.filter((x: Node) => x.type !== "RestElement") : null;
          if (props) for (const x of props) for (const k of namesIn(x.value)) add(k, n, { prop: `${n.id.name}.${x.key.name}` });
          else for (const k of namesIn(p)) add(k, n, {});
        });
      if (n.type === "ImportDeclaration" && String(n.source.value).startsWith("."))
        for (const x of n.specifiers) s.imports.set(x.local.name, { from: n.source.value, name: x.type === "ImportDefaultSpecifier" ? "default" : (x.imported?.name ?? "*") });
    });
  return s;
}

const attrs = (el: Node): Map<string, Node | null> => new Map(el.openingElement.attributes.filter((a: Node) => a.type === "JSXAttribute").map((a: Node) => [a.name.name, a.value]));

const isFn = (n: Node) => /Function|BlockStatement/.test(n.type) || (n.type === "CallExpression" && n.callee.name === "useCallback");

/** What the source of a page sends: "POST /api/x" for every write its handler can reach. */
function scan(all: Map<string, Src>) {
  const uses = new Map<string, { s: Src; at: Node }[]>(); // "Component.prop" -> the expressions passed to it
  for (const s of all.values())
    for (const b of s.body)
      each(b, (n) => {
        if (n.type !== "JSXElement" || n.openingElement.name.type !== "JSXIdentifier" || !/^[A-Z]/.test(n.openingElement.name.name)) return;
        for (const [k, v] of attrs(n)) if (v) uses.set(`${n.openingElement.name.name}.${k}`, [...(uses.get(`${n.openingElement.name.name}.${k}`) ?? []), { s, at: v }]);
      });

  const file = (s: Src, from: string) => ["", ".ts", ".tsx"].map((x) => all.get(normalize(join(dirname(s.rel), from)) + x)).find(Boolean);
  const writes = (s: Src, start: Node): Set<string> => {
    const out = new Set<string>();
    const done = new Set<Node>();
    // isHandler: `root` is itself what runs (onClick={act}), not the body around it.
    const go = (src: Src, root: Node, handler: boolean) => {
      if (done.has(root)) return;
      done.add(root);
      const bare = root.type === "JSXExpressionContainer" ? root.expression : root;
      each(root, (n, up) => {
        const parent = up[up.length - 1];
        const isHandler = handler && (n === bare || (bare.type === "MemberExpression" && n === bare.object));
        if (n.type === "CallExpression" && n.callee.type === "Identifier") {
          const [a, b] = n.arguments as Node[];
          const path = (x?: Node) => (x ? src.text.slice(x.start, x.end) : "?");
          if (n.callee.name === "post" || n.callee.name === "upload") out.add(path(a));
          if (n.callee.name === "api" && a?.value !== "GET") out.add(path(b));
        }
        if (n.type !== "Identifier" || ["post", "get", "api", "upload"].includes(n.name)) return;
        if (parent?.type === "MemberExpression" && parent.property === n && !parent.computed) return;
        if (parent?.type === "Property" && parent.key === n && !parent.shorthand) return;
        // Data is not an action: a value that is only shown or copied is followed when it is a function, called here, or passed as an on... prop.
        const called = up.some((u, i) => u.type === "CallExpression" && (up[i + 1] ?? n) === u.callee);
        const near = (src.decls.get(n.name) ?? []).filter((d) => d.from <= n.start && n.end <= d.to).sort((x, y) => x.to - x.from - (y.to - y.from))[0];
        const acts = called || isHandler;
        if (near?.init && (acts || isFn(near.init))) go(src, near.init, false);
        if (near?.prop && (acts || /\.on[A-Z]/.test(near.prop))) for (const u of uses.get(near.prop) ?? []) go(u.s, u.at, true);
        if (near) return;
        const im = src.imports.get(n.name);
        const there = im && file(src, im.from);
        if (there && /^[a-z]/.test(im.name)) for (const d of there.decls.get(im.name) ?? []) if (d.init && d.to === there.text.length && (acts || isFn(d.init))) go(there, d.init, false);
      });
    };
    go(s, start, true);
    return out;
  };

  const found: { where: string; mark: "read" | "own"; writes: string[] }[] = [];
  for (const s of all.values())
    for (const b of s.body)
      each(b, (n, up) => {
        if (n.type !== "JSXElement" || !/^(button|input|select|textarea)$/.test(n.openingElement.name.name ?? "")) return;
        const at = attrs(n);
        const around = [n, ...up.filter((u) => u.type === "JSXElement")].map(attrs);
        const mark = around.some((a) => a.has("data-own")) ? "own" : around.some((a) => a.has("data-read")) ? "read" : null;
        if (!mark) return;
        const type = at.get("type")?.value;
        const form = n.openingElement.name.name === "button" && type !== "button" ? up.filter((u) => u.type === "JSXElement" && u.openingElement.name.name === "form").pop() : undefined;
        const handlers = [...[...at].filter(([k]) => /^on[A-Z]/.test(k)).map(([, v]) => v), form && attrs(form).get("onSubmit")].filter((x): x is Node => !!x);
        found.push({ where: `${s.rel}:${s.text.slice(0, n.start).split("\n").length}`, mark, writes: [...new Set(handlers.flatMap((h) => [...writes(s, h)]))] });
      });
  return found;
}

/** viewerSelfService: exact paths and prefixes that a read-only account may write to. */
function allowed(): (path: string) => boolean {
  const go = readFileSync("../internal/core/session.go", "utf8");
  const body = /func viewerSelfService\(p string\) bool \{([\s\S]*?)\n\}/.exec(go)![1];
  const exact = [...body.matchAll(/p == "([^"]+)"/g)].map((m) => m[1]);
  const prefix = [...body.matchAll(/HasPrefix\(p, "([^"]+)"\)/g)].map((m) => m[1]);
  return (src) => {
    const p = src.replace(/^["`]|["`]$/g, "");
    return exact.includes(p) || prefix.some((x) => p.startsWith(x));
  };
}

/** Reads that are sent as POST. Only the "Try again" button of State reaches them, in dialogs whose own button is locked for a viewer. */
const DIALOG_READS = [`"/api/deploy/host/check"`, `"/api/packages/remove/preview"`, `"/api/packages/autoremove/preview"`, "`/api/sites/${site}/waf/test`"];

const refused = (found: ReturnType<typeof scan>) => {
  const ok = allowed();
  return found.flatMap((f) => f.writes.filter((w) => (f.mark === "read" || !ok(w)) && !(f.where.startsWith("src/ui.tsx:") && DIALOG_READS.includes(w))).map((w) => `${f.where} data-${f.mark} -> ${w}`));
};

describe("controls that a read-only account may use", () => {
  const all = new Map(walk("src").map((f) => [f, load(f)]));

  it("data-read never writes, data-own writes only what the server allows a viewer", () => {
    const found = scan(all);
    expect(found.length).toBeGreaterThan(100);
    expect(refused(found)).toEqual([]);
  });

  it("data-read is not on a main or a dangerous button: those open something that changes the server", () => {
    const bad = [...all.values()].flatMap((s) => [...s.text.matchAll(/<button data-read[^>]*?className="[^"]*btn-(primary|danger)/g)].map((m) => `${s.rel}:${s.text.slice(0, m.index).split("\n").length}`));
    expect(bad).toEqual([]);
  });

  it("the scan sees a write behind a function, a prop, a form and an import", () => {
    const page = (jsx: string, more: string) => new Map([
      ["src/a.tsx", load("src/a.tsx", `import { wipe } from "./b";\nimport { Kid } from "./c";\nfunction Page() {\n const job = useJob();\n const act = async () => { await post("/api/docker/images/prune", {}); };\n return ${jsx};\n}\n${more}`)],
      ["src/b.ts", load("src/b.ts", `export const wipe = () => post("/api/jobs/delete", {});`)],
      ["src/c.tsx", load("src/c.tsx", `export function Kid({ onGo }: { onGo: () => void }) { return <button data-read onClick={() => onGo()} />; }`)],
    ]);
    const bad = (jsx: string, more = "") => refused(scan(page(jsx, more)));
    expect(bad(`<button data-read onClick={() => void act()} />`)).toEqual([`src/a.tsx:6 data-read -> "/api/docker/images/prune"`]);
    expect(bad(`<Kid onGo={act} />`)).toEqual([`src/c.tsx:1 data-read -> "/api/docker/images/prune"`]);
    expect(bad(`<form onSubmit={act}><button data-own /></form>`)).toHaveLength(1);
    expect(bad(`<div data-read><button onClick={wipe} /></div>`)).toEqual([`src/a.tsx:6 data-read -> "/api/jobs/delete"`]);
    expect(bad(`<Kid onGo={() => job.all()} />`, `const useJob = () => ({ all: () => post("/api/backups/run", {}) });`)).toEqual([`src/c.tsx:1 data-read -> "/api/backups/run"`]);
    expect(bad(`<button data-own onClick={() => post("/api/me/lang", {})} />`)).toEqual([]);
    expect(bad(`<button onClick={act} />`)).toEqual([]); // no mark: locked anyway
  });

  it("every page is drawn inside the lock", () => {
    const app = readFileSync("src/App.tsx", "utf8");
    expect(app).toMatch(/useReadOnlyLock\(app, role === "viewer"/);
    expect(app).toMatch(/<div ref=\{app\} className=\{`app /);
    expect(existsSync("src/readonly.ts")).toBe(true);
    // A dialog drawn elsewhere in the document (createPortal) would escape it.
    expect([...all.values()].filter((s) => /createPortal/.test(s.text)).map((s) => s.rel)).toEqual([]);
  });
});
