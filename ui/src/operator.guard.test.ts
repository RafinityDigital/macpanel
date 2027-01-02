// Guard for the operator account. The server refuses every route that is not in operatorRoutes (internal/core/operator.go), and a page that asks for one anyway
// shows an error, or nothing at all: the list of PHP versions was empty for operators that way. This follows the code from the app through the pages that an
// operator can open and the components on them, and fails when it reaches a call to a route that is closed. Code behind isOperator() or a check for the admin
// counts as not shown. Both lists, of pages and of routes, are read from the code, not repeated here.
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, normalize } from "node:path";
import { parseAst } from "vite";
import { describe, expect, it } from "vitest";

type Node = { type: string; start: number; end: number; [k: string]: any };
interface Src { rel: string; text: string; top: Map<string, Node>; imports: Map<string, { from: string; name: string }> }
interface Call { where: string; method: string; path: string }

/** Components that an operator cannot get to, although no isOperator() stands in front of them. */
const HIDDEN: Record<string, string> = {
  PublicAccess: "the tab is not in the list of tabs for an operator (SiteDetail)",
  QueueTab: "the tab is there for an admin only (SiteDetail)",
  CloneModal: "only the Clone button opens it, which an operator does not have (SiteDetail)",
  RemoveSite: "only the card that deletes the site opens it, which an operator does not have (SiteDetail)",
  AddSite: "only the Add site button opens it, which an operator does not have (SiteList)",
  InstallModal: "only the button for a ready-made app opens it, which an operator does not have (SiteList)",
  AddDB: "only the Create button opens it, which an operator does not have (Databases)",
  VersionSwitch: "only the card about versions opens it, which an operator does not have (Databases)",
  InstallDialog: "an operator sees no engine as missing, so nothing offers to install one (useServices, Databases)",
  Login: "nobody is signed in yet",
};
/** Calls that an operator does make to a closed route, and why that is fine. */
const CLOSED: Record<string, string> = {
  "POST /api/db/{engine}/{name}/drop": "the dialog opens with the Delete button, which an operator does not have (Databases)",
};

const kids = (n: Node): Node[] => Object.entries(n).flatMap(([k, v]) => (k === "type" ? [] : Array.isArray(v) ? v.filter((x) => x && typeof x === "object") : v && typeof v === "object" && "type" in v ? [v] : []));

/** The value that a name gets inside `home`. */
function valueOf(home: Node, name: string): Node | undefined {
  if (home.type === "VariableDeclarator" && home.id.name === name) return home.init;
  for (const k of kids(home)) {
    const v = valueOf(k, name);
    if (v) return v;
  }
}

/** What a condition says about the account: true = only an operator gets past it, false = an operator never does, null = nothing. */
function forOperator(n: Node | null | undefined, home: Node): boolean | null {
  if (!n) return null;
  const value = n.type === "Identifier" && n.name !== "role" ? valueOf(home, n.name) : undefined; // const admin = getRole() === "admin"
  if (value?.type === "BinaryExpression") return forOperator(value, home);
  if (n.type === "UnaryExpression" && n.operator === "!") {
    const v = forOperator(n.argument, home);
    return v === null ? null : !v;
  }
  if (n.type === "CallExpression" && n.callee.name === "isOperator") return true;
  if (n.type === "LogicalExpression" && n.operator === "&&") return [n.left, n.right].map((x) => forOperator(x, home)).find((v) => v !== null) ?? null;
  if (n.type === "BinaryExpression" && /^[!=]==$/.test(n.operator)) {
    const isRole = (x: Node) => (x.type === "Identifier" && x.name === "role") || (x.type === "CallExpression" && x.callee.name === "getRole");
    const who = isRole(n.left) ? n.right.value : isRole(n.right) ? n.left.value : undefined;
    if (who === "operator") return n.operator === "===";
    if (typeof who === "string" && n.operator === "===") return false;
  }
  return null;
}

/** The parts of a node that an operator can get to. */
function shown(n: Node, pages: string[], home: Node): Node[] {
  if (n.type === "LogicalExpression" && n.operator === "&&" && forOperator(n.left, home) === false) return [n.left];
  if (n.type === "ConditionalExpression" || n.type === "IfStatement") {
    const v = forOperator(n.test, home);
    return [n.test, v === false ? null : n.consequent, v === true ? null : n.alternate].filter((x): x is Node => !!x);
  }
  if (n.type === "SwitchStatement" && /\bpage$/.test(n.discriminant.property?.name ?? "")) return n.cases.filter((c: Node) => !c.test || pages.includes(c.test.value));
  if (n.type === "BlockStatement") {
    const end = n.body.findIndex((s: Node) => s.type === "IfStatement" && forOperator(s.test, home) === true && /^Return/.test(s.consequent.type === "BlockStatement" ? (s.consequent.body.at(-1)?.type ?? "") : s.consequent.type));
    return end < 0 ? n.body : n.body.slice(0, end + 1);
  }
  return kids(n);
}

function load(rel: string, text: string): Src {
  const s: Src = { rel, text, top: new Map(), imports: new Map() };
  for (const b of parseAst(text, { lang: rel.endsWith("x") ? "tsx" : "ts" }).body as unknown as Node[]) {
    const d = (/^Export/.test(b.type) && b.declaration) || b;
    if (d.type === "FunctionDeclaration" && d.id) s.top.set(d.id.name, d);
    if (b.type === "ExportDefaultDeclaration") s.top.set("default", d);
    if (d.type === "VariableDeclaration") for (const v of d.declarations) if (v.id.type === "Identifier" && v.init) s.top.set(v.id.name, v.init);
    if (b.type === "ImportDeclaration" && String(b.source.value).startsWith("."))
      for (const x of b.specifiers) s.imports.set(x.local.name, { from: b.source.value, name: x.type === "ImportDefaultSpecifier" ? "default" : (x.imported?.name ?? "*") });
    if (/^Export(Named|All)/.test(b.type) && b.source && String(b.source.value).startsWith("."))
      for (const x of b.specifiers ?? []) s.imports.set(x.exported.name, { from: b.source.value, name: x.local.name });
  }
  return s;
}

/** Every call to the server that an operator can reach from one component. `read` gives the source of a file, or null. */
function callsFrom(rel: string, name: string, pages: string[], read: (rel: string) => string | null, hidden: Record<string, string>) {
  const files = new Map<string, Src | null>();
  const src = (rel: string): Src | null => {
    if (!files.has(rel)) {
      const text = read(rel);
      files.set(rel, text === null ? null : load(rel, text));
    }
    return files.get(rel) ?? null;
  };
  const find = (s: Src, from: string) => ["", ".ts", ".tsx"].map((x) => normalize(join(dirname(s.rel), from)) + x).filter((f) => /\.tsx?$/.test(f)).map(src).find((x) => x) ?? null;
  const calls: Call[] = [];
  const met = new Set<string>(); // the hidden components that were passed over
  const done = new Set<Node>();

  const follow = (s: Src, n: string) => {
    if (n in hidden) return void met.add(n);
    const im = s.imports.get(n);
    if (!s.top.has(n) && im) {
      const there = find(s, im.from);
      if (there && im.name !== "default" && im.name in hidden) return void met.add(im.name);
      return void (there && follow(there, im.name));
    }
    const at = s.top.get(n);
    if (at && !done.has(at)) {
      done.add(at);
      walk(s, at, at);
    }
  };
  /** The address of a call, with {} for what is filled in. A name is looked up in the same component, then in its file (a prop with the same name). */
  const address = (s: Src, x: Node | undefined, home: Node, deep = 0): string => {
    if (!x || deep > 6) return "?";
    if (x.type === "TSAsExpression") return address(s, x.expression, home, deep + 1);
    if (x.type === "CallExpression" && x.callee.type === "Identifier") return address(s, x.callee, home, deep + 1);
    if (x.type === "ArrowFunctionExpression") return address(s, x.body.type === "BlockStatement" ? x.body.body.find((b: Node) => b.type === "ReturnStatement")?.argument : x.body, home, deep + 1);
    if (x.type === "Literal" && typeof x.value === "string") return x.value;
    if (x.type === "TemplateLiteral") return x.quasis.map((q: Node, i: number) => q.value.cooked + (i < x.expressions.length ? (i === 0 && !q.value.cooked ? address(s, x.expressions[0], home, deep + 1) : "{}") : "")).join("");
    if (x.type === "Identifier") {
      const init = valueOf(home, x.name) ?? [...s.top.values()].map((d) => valueOf(d, x.name)).find((v) => v);
      return init ? address(s, init, home, deep + 1) : "?";
    }
    return "?";
  };
  const walk = (s: Src, n: Node, home: Node) => {
    if (n.type === "CallExpression" && ["get", "post", "upload", "api"].includes(n.callee.name) && s.rel !== "src/api.ts") {
      const [a, b] = n.arguments as Node[];
      const where = `${s.rel}:${s.text.slice(0, n.start).split("\n").length}`;
      if (n.callee.name === "api") calls.push({ where, method: a?.value ?? "?", path: address(s, b, home) });
      else calls.push({ where, method: n.callee.name === "get" ? "GET" : "POST", path: address(s, a, home) });
    }
    if (n.type === "Identifier" || n.type === "JSXIdentifier") follow(s, n.name);
    if (n.type === "MemberExpression" && !n.computed) return walk(s, n.object, home);
    if (n.type === "Property" && !n.computed) return walk(s, n.value, home);
    if (n.type === "JSXAttribute") return void (n.value && walk(s, n.value, home));
    for (const k of shown(n, pages, home)) walk(s, k, home);
  };
  follow(src(rel)!, name);
  return { calls, met };
}

interface Route { key: string; method: string; parts: string[] }
const routeOf = (key: string): Route => ({ key, method: key.split(" ")[0], parts: key.split(" ")[1].split("/") });

/** The routes that answer a call: the most literal one, as the server picks it. What is filled in can also stand for a fixed word, when there is no route otherwise. */
function routesOf(c: Call, all: Route[]): Route[] {
  const parts = c.path.split("?")[0].split("/");
  const fits = (r: Route, loose: boolean) => r.method === c.method && r.parts.length === parts.length && r.parts.every((p, i) => p.startsWith("{") || p === parts[i] || (loose && parts[i].includes("{}")));
  const literal = (r: Route) => r.parts.filter((p) => !p.startsWith("{")).length;
  const strict = all.filter((r) => fits(r, false)).sort((a, b) => literal(b) - literal(a));
  return strict.length ? strict.slice(0, 1) : all.filter((r) => fits(r, true));
}

const closedCalls = (calls: Call[], all: Route[], open: Set<string>, fine: Record<string, string>) =>
  calls.flatMap((c) => {
    const rs = routesOf(c, all);
    if (!rs.length) return [`${c.where}: ${c.method} ${c.path} is no route that this test can read`];
    return rs.filter((r) => !open.has(r.key) && !(r.key in fine)).map((r) => `${c.where}: ${r.key}`);
  });

describe("what an operator can press", () => {
  const go = readFileSync("../internal/core/operator.go", "utf8");
  const open = new Set([...go.matchAll(/"((?:GET|POST) \/api\/[^"]+)": "(?:own|site|db)"/g)].map((m) => m[1]));
  const api = JSON.parse(readFileSync("../docs/openapi.json", "utf8")) as { paths: Record<string, Record<string, unknown>> };
  const all = Object.entries(api.paths).flatMap(([p, ms]) => Object.keys(ms).map((m) => routeOf(`${m.toUpperCase()} ${p}`)));
  const pages = [.../OPERATOR_PAGES = \[([^\]]+)\]/.exec(readFileSync("src/role.ts", "utf8"))![1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
  const found = callsFrom("src/App.tsx", "default", pages, (f) => (existsSync(f) ? readFileSync(f, "utf8") : null), HIDDEN);

  it("the pages of an operator only call what the server allows them", () => {
    expect(closedCalls(found.calls, all, open, CLOSED)).toEqual([]);
  });

  it("the scan reaches the pages, and every exception is still needed", () => {
    const seen = new Set(found.calls.flatMap((c) => routesOf(c, all).map((r) => r.key)));
    for (const k of ["GET /api/sites", "POST /api/sites/{name}/settings", "GET /api/php", "GET /api/sites/{name}/hook", "POST /api/db/{engine}/{name}/dbusers/{user}/passwd", "GET /api/me/sessions", "POST /api/me/2fa/enable"]) expect(seen).toContain(k);
    expect(Object.keys(HIDDEN).filter((k) => !found.met.has(k))).toEqual([]);
    expect(Object.keys(CLOSED).filter((k) => !seen.has(k) || open.has(k))).toEqual([]);
  });

  it("finds a closed call in a component, a hook and a menu, and passes over what is not shown", () => {
    const files: Record<string, string> = {
      "src/a.tsx": `import Page, { Other } from "./b";\nexport default function App() { const role = "x"; switch (route.page) { case "website": return <Page />; case "docker": return <Other />; } }`,
      "src/b.tsx":
        `import { useList } from "./c";\nexport function Other() { get("/api/docker"); }\nfunction Secret() { get("/api/secret"); }\n` +
        `export default function Page() {\n const list = useList();\n const base = \`/api/sites/\${name}\`;\n const act = () => post(\`\${base}/remove\`);\n` +
        ` return <>{!isOperator() && <Secret />}{isOperator() ? null : <Secret />}{getRole() === "admin" && <Secret />}<button onClick={act} /></>;\n}`,
      "src/c.ts": `export const useList = () => useLoad(() => get("/api/list?all=1"));\nexport function early() { if (isOperator()) return; get("/api/secret"); }`,
    };
    const routes = ["GET /api/docker", "GET /api/secret", "GET /api/list", "POST /api/sites/{name}/{action}", "POST /api/sites/{name}/remove"].map(routeOf);
    const { calls } = callsFrom("src/a.tsx", "default", ["website"], (f) => files[f] ?? null, {});
    expect(closedCalls(calls, routes, new Set(["POST /api/sites/{name}/{action}"]), {})).toEqual(["src/c.ts:1: GET /api/list", "src/b.tsx:7: POST /api/sites/{name}/remove"]);
    expect(callsFrom("src/c.ts", "early", [], (f) => files[f] ?? null, {}).calls).toEqual([]);
  });
});
