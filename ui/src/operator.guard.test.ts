// Guard for the roles that an admin makes. The server refuses every route that the rights of a role do not include (internal/core/operator.go), and a page that
// asks for one anyway shows an error, or nothing at all: the list of PHP versions was once empty that way. For one set of rights after the other this follows the
// code from the app through the pages, tabs, buttons and dialogs that somebody with those rights can get to, and fails when it reaches a call that the server
// refuses, or a link to a page or tab that is closed to them. Conditions are read as the panel reads them: can(), mayOpen(), mayOpenTab() and isOperator() are the functions of role.ts themselves. A dialog counts
// as reachable only when something reachable opens it.
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, normalize } from "node:path";
import { parseAst } from "vite";
import { afterAll, describe, expect, it } from "vitest";
import { can, given, mayOpen, mayOpenTab, NEEDS, setRole, type Right } from "./role";

type Node = { type: string; start: number; end: number; [k: string]: any };
interface Src { rel: string; text: string; top: Map<string, Node>; imports: Map<string, { from: string; name: string }> }
interface Call { where: string; method: string; path: string }
interface Link { where: string; to: string }
type Read = (rel: string) => string | null;

const keys = (method: string, base: string, ...rest: string[]) => rest.map((r) => `${method} ${base}${r}`);
const SITE = "/api/sites/{name}";
const DB = "/api/db/{engine}/{name}";
/** Which right opens which route, as the server has it. "own" is open to every account, and "db" takes one of the two rights for databases. */
const ROUTES: Record<Right | "own" | "db", string[]> = {
  own: [
    ...keys("POST", "/api/auth", "/logout", "/stepup"),
    ...keys("GET", "/api/me", "", "/2fa", "/devices", "/sessions"),
    ...keys("POST", "/api/me", "/2fa/setup", "/2fa/enable", "/2fa/disable", "/lang", "/profile", "/password", "/devices/revoke", "/sessions/revoke", "/sessions/revoke-others"),
    ...keys("GET", "/api/security", "/logins", "/new-logins"), "POST /api/security/new-logins/ack", // what the right "logins" adds is more rows, not a route
    "GET /api/docs", "GET /api/jobs/active", "GET /api/jobs/{id}",
  ],
  view: ["GET /api/sites", "GET /api/uptime", ...keys("GET", SITE, "/folder", "/settings", "/logs", "/stats", "/traffic", "/uptime")],
  config: ["GET /api/php", ...keys("GET", SITE, "/config", "/ssl", "/pages", "/auth"), ...keys("POST", SITE, "/settings", "/config", "/restore", "/ssl/renew", "/pages", "/maintenance", "/auth/users", "/auth/users/{user}/remove", "/{action}")],
  env: [...keys("GET", SITE, "/env", "/env/keys"), ...keys("POST", SITE, "/env")],
  deploy: [...keys("GET", SITE, "/deploy", "/deploy/history", "/laravel"), ...keys("POST", SITE, "/deploy", "/deploy/rollback", "/laravel")],
  copies: [...keys("GET", SITE, "/previews", "/previews/check", "/previews/branches"), ...keys("POST", SITE, "/previews", "/previews/settings", "/preview/update", "/preview/refill", "/preview/keep", "/preview/remove")],
  hook: [...keys("GET", SITE, "/hook"), ...keys("POST", SITE, "/hook", "/hook/remove")],
  queue: [...keys("GET", SITE, "/queue"), ...keys("POST", SITE, "/queue")],
  db: ["GET /api/db", "GET /api/db/sizes"],
  dbBackup: [...keys("GET", DB, "/dumps"), ...keys("POST", DB, "/dump", "/restore", "/upload")],
  dbUsers: [...keys("GET", DB, "/users", "/dbusers"), ...keys("POST", DB, "/passwd", "/creds", "/dbusers", "/dbusers/{user}/passwd", "/dbusers/{user}/privs", "/dbusers/{user}/remove")],
  logins: [],
};
const ALL = Object.keys(ROUTES).filter((k) => k !== "own" && k !== "db") as Right[];
const openTo = (rights: readonly Right[]) => new Set([...ROUTES.own, ...rights.flatMap((r) => ROUTES[r]), ...(rights.includes("dbBackup") || rights.includes("dbUsers") ? ROUTES.db : [])]);
/** Routes that no page asks for: they are for the CLI and the API. */
const UNUSED = [...keys("GET", SITE, "/folder", "/stats"), "GET /api/uptime"];

/** Components that cannot be reached although the scan cannot see why. */
const HIDDEN: Record<string, string> = {
  Login: "nobody is signed in yet",
  InstallDialog: "no engine counts as missing for a role, because it cannot read the services (useServices), so nothing offers to install one (Databases)",
};

/** Files and places with links that no role gets to see, although the scan finds them. */
const UNSEEN: Record<string, string> = {
  "src/route.ts": "old addresses, which are replaced with new ones",
  "src/features/search/model.ts": "rank() leaves out the pages that are closed (model.test.ts)",
  "src/pages/Sites.tsx #/database": "the note after adding a site, which only an admin does",
  "src/pages/Databases.tsx #/aplikasi/{}": "no engine counts as stopped for a role, for the same reason as InstallDialog above",
};

const kids = (n: Node): Node[] => Object.entries(n).flatMap(([k, v]) => (k === "type" ? [] : Array.isArray(v) ? v.filter((x) => x && typeof x === "object") : v && typeof v === "object" && "type" in v ? [v] : []));
const bare = (n: Node | null | undefined): Node | undefined => (n && /^(TS(As|NonNull|Satisfies)|Parenthesized)Expression$/.test(n.type) ? bare(n.expression) : (n ?? undefined));

interface Names { values: Map<string, Node>; states: Map<string, { set: string; start: unknown }>; setters: Map<string, string> }
const names = new WeakMap<Node, Names>();
/** What is declared inside one component: values by name, and the states with what they start as (undefined: not a plain value). */
function namesOf(home: Node): Names {
  const had = names.get(home);
  if (had) return had;
  const out: Names = { values: new Map(), states: new Map(), setters: new Map() };
  const see = (n: Node) => {
    if (n.type === "FunctionDeclaration" && n.id && n !== home && !out.values.has(n.id.name)) out.values.set(n.id.name, n);
    if (n.type === "VariableDeclarator" && n.init) {
      const init = bare(n.init)!;
      if (n.id.type === "Identifier" && !out.values.has(n.id.name)) out.values.set(n.id.name, init);
      const [x, set] = n.id.type === "ArrayPattern" ? n.id.elements : [];
      if (x && set && init.type === "CallExpression" && init.callee.name === "useState") {
        const first = bare(init.arguments[0]);
        out.states.set(x.name, { set: set.name, start: !first ? undefined : first.type === "Literal" ? first.value : NaN });
        out.setters.set(set.name, x.name);
      }
    }
    kids(n).forEach(see);
  };
  see(home);
  names.set(home, out);
  return out;
}

const parsed = new Map<string, Src>();
function load(rel: string, text: string): Src {
  const had = parsed.get(rel);
  if (had?.text === text) return had;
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
  parsed.set(rel, s);
  return s;
}

/** Every call to the server and every link in the panel that somebody with the role that is set now can reach from one component. `read` gives the source of a file, or null. */
function callsFrom(rel: string, name: string, read: Read, hidden: Record<string, string> = {}) {
  /** What a state was set to by something reachable. NaN stands for a value that is not written out. */
  const opened = new Map<Node, Map<string, Set<unknown>>>();
  let more = true;
  let calls: Call[] = [];
  let links: Link[] = [];
  let met = new Set<string>();
  const src = (f: string): Src | null => {
    const text = read(f);
    return text === null ? null : load(f, text);
  };
  const find = (s: Src, from: string) => ["", ".ts", ".tsx"].map((x) => normalize(join(dirname(s.rel), from)) + x).filter((f) => /\.tsx?$/.test(f)).map(src).find((x) => x) ?? null;

  /** All that a state can be: what it starts as, and what it was set to. */
  const canBe = (home: Node, state: string): unknown[] => [namesOf(home).states.get(state)!.start, ...(opened.get(home)?.get(state) ?? [])];
  const unknown = (v: unknown) => typeof v === "number" && Number.isNaN(v);

  /** What a condition comes to for this role: true, false, or null when it depends on something else. */
  const truth = (x: Node | null | undefined, home: Node): boolean | null => {
    const n = bare(x);
    if (!n) return null;
    if (n.type === "Literal") return !!n.value;
    if (n.type === "UnaryExpression" && n.operator === "!") {
      const v = truth(n.argument, home);
      return v === null ? null : !v;
    }
    if (n.type === "LogicalExpression" && n.operator !== "??") {
      const stop = n.operator === "||";
      const [l, r] = [truth(n.left, home), truth(n.right, home)];
      return l === stop || r === stop ? stop : l === null || r === null ? null : !stop;
    }
    if (n.type === "CallExpression") {
      const args = n.arguments.map((a: Node) => bare(a)?.value);
      const plain = args.length > 0 && args.every((a: unknown) => typeof a === "string");
      if (n.callee.name === "isOperator") return true;
      if (n.callee.name === "can" && plain) return can(...args);
      if (n.callee.name === "mayOpen" && typeof args[0] === "string") return mayOpen(args[0], "operator");
      if (n.callee.name === "mayOpenTab" && plain) return mayOpenTab(args[0]);
      return null;
    }
    if (n.type === "BinaryExpression" && /^[!=]==$/.test(n.operator)) {
      const [a, b] = bare(n.left)!.type === "Literal" ? [bare(n.right)!, bare(n.left)!] : [bare(n.left)!, bare(n.right)!];
      const not = n.operator === "!==";
      if (b.type !== "Literal") return null;
      if ((a.type === "Identifier" && a.name === "role") || (a.type === "CallExpression" && a.callee.name === "getRole")) return (b.value === "operator") !== not;
      if (a.type !== "Identifier") return null;
      if (a.name === "tab" && typeof b.value === "string" && !mayOpenTab(b.value)) return not;
      if (namesOf(home).states.has(a.name)) {
        const all = canBe(home, a.name);
        if (!all.some((v) => unknown(v) || v === b.value)) return not;
        if (all.every((v) => v === b.value)) return !not;
      }
      return null;
    }
    if (n.type === "Identifier" && n.name !== "role") {
      if (namesOf(home).states.has(n.name)) return canBe(home, n.name).some((v) => unknown(v) || !!v) ? null : false;
      const value = namesOf(home).values.get(n.name);
      return value && /^(Binary|Logical|Unary|Call)Expression$/.test(value.type) ? truth(value, home) : null;
    }
    return null;
  };

  /** The parts of a node that can be reached. */
  const shown = (n: Node, home: Node): Node[] => {
    if (n.type === "LogicalExpression" && n.operator !== "??" && truth(n.left, home) === (n.operator === "||")) return [n.left];
    if (n.type === "ConditionalExpression" || n.type === "IfStatement") {
      const v = truth(n.test, home);
      return [n.test, v === false ? null : n.consequent, v === true ? null : n.alternate].filter((x): x is Node => !!x);
    }
    if (n.type === "SwitchStatement" && /\bpage$/.test(n.discriminant.property?.name ?? "")) return n.cases.filter((c: Node) => !c.test || mayOpen(c.test.value, "operator"));
    if (n.type === "BlockStatement") {
      const end = n.body.findIndex((s: Node) => s.type === "IfStatement" && truth(s.test, home) === true && /^Return/.test(s.consequent.type === "BlockStatement" ? (s.consequent.body.at(-1)?.type ?? "") : s.consequent.type));
      return end < 0 ? n.body : n.body.slice(0, end + 1);
    }
    return kids(n);
  };

  while (more) {
    more = false;
    calls = [];
    links = [];
    met = new Set();
    const done = new Set<Node>();
    const open = (home: Node, state: string, value: unknown) => {
      const of = opened.get(home) ?? opened.set(home, new Map()).get(home)!;
      const had = of.get(state) ?? of.set(state, new Set()).get(state)!;
      if (had.has(value)) return;
      had.add(value);
      more = true;
    };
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
    const address = (s: Src, node: Node | undefined, home: Node, deep = 0): string => {
      const x = bare(node);
      if (!x || deep > 6) return "?";
      if (x.type === "CallExpression" && x.callee.type === "Identifier") return address(s, x.callee, home, deep + 1);
      if (x.type === "ArrowFunctionExpression") return address(s, x.body.type === "BlockStatement" ? x.body.body.find((b: Node) => b.type === "ReturnStatement")?.argument : x.body, home, deep + 1);
      if (x.type === "Literal" && typeof x.value === "string") return x.value;
      if (x.type === "TemplateLiteral") return x.quasis.map((q: Node, i: number) => q.value.cooked + (i < x.expressions.length ? (i === 0 && !q.value.cooked ? address(s, x.expressions[0], home, deep + 1) : "{}") : "")).join("");
      if (x.type === "Identifier") {
        const init = namesOf(home).values.get(x.name) ?? [...s.top.values()].map((d) => namesOf(d).values.get(x.name)).find((v) => v);
        return init ? address(s, init, home, deep + 1) : "?";
      }
      return "?";
    };
    /** Declared, but only reached where its name is used: a handler, or a piece of the page that is put in later. */
    const waits = (init: Node | undefined) => !!init && /^(ArrowFunctionExpression|FunctionExpression|JSXElement|JSXFragment|LogicalExpression|ConditionalExpression|ObjectExpression)$/.test(init.type);
    const lineOf = (s: Src, n: Node) => `${s.rel}:${s.text.slice(0, n.start).split("\n").length}`;
    const walk = (s: Src, n: Node, home: Node): void => {
      const to = n.type === "Literal" ? n.value : n.type === "TemplateLiteral" ? n.quasis.map((q: Node) => q.value.cooked).join("{}") : "";
      if (typeof to === "string" && to.startsWith("#/")) links.push({ where: lineOf(s, n), to });
      if (n.type === "CallExpression") {
        const [a, b] = n.arguments as Node[];
        if (["get", "post", "upload", "api"].includes(n.callee.name) && s.rel !== "src/api.ts") {
          const where = lineOf(s, n);
          if (n.callee.name === "api") calls.push({ where, method: a?.value ?? "?", path: address(s, b, home) });
          else calls.push({ where, method: n.callee.name === "get" ? "GET" : "POST", path: address(s, a, home) });
        }
        const state = namesOf(home).setters.get(n.callee.name);
        if (state) {
          const v = bare(a);
          open(home, state, v?.type === "Literal" ? v.value : NaN);
          return n.arguments.forEach((x: Node) => walk(s, x, home));
        }
      }
      if (n.type === "VariableDeclarator") return void (n.init && !(n.id.type === "Identifier" && waits(bare(n.init))) && walk(s, n.init, home)); // its name is not a use of it
      if (n.type === "FunctionDeclaration" && n !== home) return;
      if (n.type === "Identifier" || n.type === "JSXIdentifier") {
        const local = namesOf(home);
        const state = local.setters.get(n.name);
        if (state) return open(home, state, NaN); // handed on: whoever gets it can set anything
        const value = local.values.get(n.name);
        if (!value) return follow(s, n.name);
        if ((value.type === "FunctionDeclaration" || waits(value)) && !done.has(value)) {
          done.add(value);
          for (const k of shown(value, home)) walk(s, k, home);
        }
        return;
      }
      if (n.type === "MemberExpression" && !n.computed) return walk(s, n.object, home);
      if (n.type === "Property" && !n.computed) return walk(s, n.value, home);
      if (n.type === "JSXAttribute") return void (n.value && walk(s, n.value, home));
      for (const k of shown(n, home)) walk(s, k, home);
    };
    follow(src(rel)!, name);
  }
  return { calls, links, met };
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

const closedCalls = (calls: Call[], all: Route[], open: ReadonlySet<string>) =>
  calls.flatMap((c) => {
    const rs = routesOf(c, all);
    if (!rs.length) return [`${c.where}: ${c.method} ${c.path} is no route that this test can read`];
    return rs.filter((r) => !open.has(r.key)).map((r) => `${c.where}: ${r.key}`);
  });

/** Links to a page, or a tab of a site, that the role that is set now cannot open. What is filled in can be anything and is not judged. */
const closedLinks = (links: Link[]) =>
  links.flatMap(({ where, to }) => {
    const file = where.split(":")[0];
    if (file in UNSEEN || `${file} ${to}` in UNSEEN) return [];
    const [, page, , tab = ""] = to.split("/");
    const closed = (!page.includes("{}") && !mayOpen(page, "operator")) || (page === "website" && !tab.includes("{}") && !mayOpenTab(tab));
    return closed ? [`${where}: ${to}`] : [];
  });

/** A right together with what it cannot do without. */
const whole = (r: Right): Right[] => [r, ...(NEEDS[r] ? whole(NEEDS[r]) : [])];

afterAll(() => setRole("admin"));

describe("what a role that an admin made can press", () => {
  const api = JSON.parse(readFileSync("../docs/openapi.json", "utf8")) as { paths: Record<string, Record<string, unknown>> };
  const all = Object.entries(api.paths).flatMap(([p, ms]) => Object.keys(ms).map((m) => routeOf(`${m.toUpperCase()} ${p}`)));
  const read: Read = (f) => (existsSync(f) ? readFileSync(f, "utf8") : null);
  const reached = (rights: readonly Right[]) => {
    setRole("operator", rights);
    return callsFrom("src/App.tsx", "default", read, HIDDEN);
  };
  const keysOf = (calls: Call[]) => new Set(calls.flatMap((c) => routesOf(c, all).map((r) => r.key)));
  const full = reached(ALL);

  it("the table of this test is the one of the server", () => {
    const here = new Set(Object.values(ROUTES).flat());
    expect([...here].filter((k) => !all.some((r) => r.key === k))).toEqual([]);
    const go = readFileSync("../internal/core/operator.go", "utf8");
    const routes = (text: string) => [...text.matchAll(/"((?:GET|POST) \/api\/[^"]+)"/g)].map((m) => m[1]).sort();
    const rights = read("../internal/store/roles.go");
    if (!rights) { // the server of 1.17: one list, without the queue
      expect(routes(go)).toEqual([...here].filter((k) => !ROUTES.queue.includes(k)).sort());
      return;
    }
    const idOf = new Map([...rights.matchAll(/\b(Right\w+)\s+Right\s*=\s*"(\w+)"/g)].map((m) => [m[1], m[2]]));
    const server = [...go.matchAll(/^\t(?:""|store\.(Right\w+)): \{\n([\s\S]*?)^\t\},/gm)].map(([, name, lines]) => [name ? idOf.get(name) : "own", routes(lines)]);
    const mine = (["own", ...ALL] as const).map((r) => [r, [...ROUTES[r], ...(r === "dbBackup" || r === "dbUsers" ? ROUTES.db : [])].sort()] as const);
    expect(Object.fromEntries(server)).toEqual(Object.fromEntries(mine.filter(([, keys]) => keys.length > 0)));
  });

  it.each([
    ["none", []],
    ...ALL.map((r) => [`only ${r}`, whole(r)] as [string, Right[]]),
    ...ALL.map((r) => [`all but ${r}`, given(ALL.filter((x) => x !== r))] as [string, Right[]]),
    ["all", ALL],
  ] as [string, Right[]][])("rights: %s: no page, tab, button or dialog asks for what the server refuses", (_, rights) => {
    const { calls, links } = reached(rights);
    expect(closedCalls(calls, all, openTo(rights))).toEqual([]);
    expect(closedLinks(links)).toEqual([]);
  });

  it("with all rights everything that the server allows can be reached, and with one right everything that belongs to it", () => {
    const seen = keysOf(full.calls);
    expect(Object.values(ROUTES).flat().filter((k) => !seen.has(k)).sort()).toEqual([...UNUSED].sort());
    for (const r of ALL) {
      const mine = keysOf(reached(whole(r)).calls);
      expect(ROUTES[r].filter((k) => !mine.has(k) && !UNUSED.includes(k)), r).toEqual([]);
    }
  });

  it("every exception is still needed", () => {
    expect(Object.keys(HIDDEN).filter((k) => !full.met.has(k))).toEqual([]);
    const found = full.links.flatMap(({ where, to }) => [where.split(":")[0], `${where.split(":")[0]} ${to}`]);
    expect(Object.keys(UNSEEN).filter((k) => !found.includes(k))).toEqual([]);
  });
});

describe("how the scan reads the code", () => {
  const scan = (files: Record<string, string>, start: [string, string], routes: string[], open: string[] = []) => closedCalls(callsFrom(start[0], start[1], (f) => files[f] ?? null).calls, routes.map(routeOf), new Set(open));
  const page = (jsx: string, before = "") => scan({ "src/a.tsx": `export default function A() {\n${before}\nreturn <>${jsx}</>; }\nfunction Secret() { get("/api/secret"); }` }, ["src/a.tsx", "default"], ["GET /api/secret", "POST /api/secret"]);
  const found = ["src/a.tsx:4: GET /api/secret"];

  it("finds a closed call in a component, a hook and a menu, and passes over what is not shown", () => {
    setRole("operator", ["view"]);
    const files: Record<string, string> = {
      "src/a.tsx": `import Page, { Other } from "./b";\nexport default function App() { const role = "x"; switch (route.page) { case "website": return <Page />; case "docker": return <Other />; } }`,
      "src/b.tsx":
        `import { useList } from "./c";\nexport function Other() { get("/api/docker"); }\nfunction Secret() { get("/api/secret"); }\n` +
        `export default function Page() {\n const list = useList();\n const base = \`/api/sites/\${name}\`;\n const act = () => post(\`\${base}/remove\`);\n` +
        ` return <>{!isOperator() && <Secret />}{isOperator() ? null : <Secret />}{getRole() === "admin" && <Secret />}<button onClick={act} /></>;\n}`,
      "src/c.ts": `export const useList = () => useLoad(() => get("/api/list?all=1"));\nexport function early() { if (isOperator()) return; get("/api/secret"); }`,
    };
    const routes = ["GET /api/docker", "GET /api/secret", "GET /api/list", "POST /api/sites/{name}/{action}", "POST /api/sites/{name}/remove"];
    expect(scan(files, ["src/a.tsx", "default"], routes, ["POST /api/sites/{name}/{action}"])).toEqual(["src/c.ts:1: GET /api/list", "src/b.tsx:7: POST /api/sites/{name}/remove"]);
    expect(scan(files, ["src/c.ts", "early"], routes)).toEqual([]);
  });

  it("a condition on a right is read for the role that is looked at", () => {
    setRole("operator", ["view", "deploy"]);
    for (const jsx of [`{can("env") && <Secret />}`, `{can("dbBackup", "dbUsers") && <Secret />}`, `{can("deploy") ? null : <Secret />}`, `{x && !can("view") && <Secret />}`, `{tab === "env" ? <Secret /> : null}`, `{mayOpen("database") && <Secret />}`]) expect(page(jsx), jsx).toEqual([]);
    for (const jsx of [`{can("deploy") && <Secret />}`, `{can("env", "deploy") && <Secret />}`, `{can("env") ? null : <Secret />}`, `{(x || can("env")) && <Secret />}`, `{tab === "deploy" ? <Secret /> : null}`, `{mayOpen("website") && <Secret />}`]) expect(page(jsx), jsx).toEqual(found);
    expect(page(`{form && <Secret />}`, `const form = can("config") && y;`)).toEqual([]);
  });

  it("a link to a closed page or tab is found, also when a part of it is filled in", () => {
    setRole("operator", ["view", "deploy"]);
    const links = (jsx: string) => closedLinks(callsFrom("src/a.tsx", "default", (f) => (f === "src/a.tsx" ? `export default () => <>${jsx}</>;` : null)).links);
    expect(links(`<a href="#/website" /><a href={\`#/website/\${name}/deploy\`} /><a href={\`#/website/\${name}/\${tab}\`} />{can("env") && <a href="#/tugas" />}`)).toEqual([]);
    expect(links(`<a href="#/tugas" /><a href={\`#/website/\${name}/env\`} />`)).toEqual(["src/a.tsx:1: #/tugas", "src/a.tsx:1: #/website/{}/env"]);
  });

  it("a dialog is reached through the button that opens it, also by way of a function or a piece of the page", () => {
    setRole("operator", ["view"]);
    const state = `const [open, setOpen] = useState(false); const [ask, setAsk] = useState(null);`;
    const button = `<button onClick={() => setOpen(true)} />`;
    expect(page(`{open && <Secret />}{can("env") && ${button}}`, state)).toEqual([]);
    expect(page(`{open && <Secret />}<button onClick={() => setOpen(false)} />`, state)).toEqual([]);
    expect(page(`{open && <Secret />}${button}`, state)).toEqual(found);
    expect(page(`{open && <Secret />}{can("env") && show}`, `${state} const show = ${button};`)).toEqual([]);
    expect(page(`{open && <Secret />}{can("view") && show}`, `${state} const show = ${button};`)).toEqual(found);
    expect(page(`{open && <Secret />}<Child onOpen={setOpen} />`, state)).toEqual(found);
    expect(page(`{ask === "b" && <Secret />}<button onClick={() => setAsk("a")} />`, state)).toEqual([]);
    expect(page(`{ask === "b" && <Secret />}<button onClick={() => setAsk("b")} />`, state)).toEqual(found);
    expect(page(`{ask !== null && <Secret />}<button onClick={() => setAsk(null)} />`, state)).toEqual([]);
    expect(page(`{ask !== null && <Secret />}<button onClick={() => setAsk("")} />`, state)).toEqual(found);
    expect(page(`{can("env") && <button onClick={act} />}`, `const act = () => post("/api/secret");`)).toEqual([]);
    expect(page(`<button onClick={act} />`, `const act = () => post("/api/secret");`)).toEqual(["src/a.tsx:2: POST /api/secret"]);
  });
});
