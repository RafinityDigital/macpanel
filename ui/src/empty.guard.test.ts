import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { parseAst } from "vite";
import { describe, expect, it } from "vitest";
import { LOCALES } from "./i18n";

// Guard for empty states: every empty list uses EmptyState (kind + title + description + action), not a bare gray sentence.
const walk = (d: string): string[] => readdirSync(d).flatMap((n) => (statSync(join(d, n)).isDirectory() ? (n === "i18n" ? [] : walk(join(d, n))) : n.endsWith(".tsx") && !n.includes(".test.") ? [join(d, n)] : []));
const files = walk("src");
const read = (f: string) => readFileSync(f, "utf8");

/** i18n keys whose name says that something is empty. */
const EMPTY_KEY = /t\("[\w.-]*(?:\.empty|\.none|[Nn]one[A-Z]?\w*|[Ee]mpty\w*|[Nn]oMatch|\.no[A-Z]\w*)"/;

describe("empty states use EmptyState", () => {
  it("no State with the old emptyText (use emptyState: kind, title, desc, action)", () => {
    const bad = files.flatMap((f) => read(f).split("\n").flatMap((l, i) => (/\bemptyText=/.test(l) ? [`${f}:${i + 1}`] : [])));
    expect(bad).toEqual([]);
  });

  it("every State with the prop empty also passes emptyState", () => {
    const bad: string[] = [];
    for (const f of files) {
      const s = read(f);
      for (const m of s.matchAll(/<State\b([^>]|=>)*?>/g)) {
        const tag = m[0];
        if (/\bempty=\{/.test(tag) && !/\bemptyState=\{/.test(tag)) bad.push(`${f}:${s.slice(0, m.index).split("\n").length}`);
      }
    }
    expect(bad).toEqual([]);
  });

  it("no bare <p className=\"muted\"> with an empty-state text (none/empty/noMatch) and no plain .state box for an empty list", () => {
    const bad: string[] = [];
    for (const f of files) {
      if (f.endsWith("features/search/Search.tsx")) continue; // a dialog: one line under its field, not the empty state of a page
      read(f).split("\n").forEach((l, i) => {
        if (/<(p|li|div)\s+className="[^"]*\bmuted\b[^"]*"[^>]*>\s*\{[^}]*/.test(l) && EMPTY_KEY.test(l) && !/noneSel|hintNone|noTtl|noFlag|noReply|noAge|noProgram|noStatus|noRemote|noGit|noClip|noOutput|noShim|noTrend|dnsNone|res\.none|swapNone|ov\.net\.none|net\.none|dns\.none|bk\.none|cert\.none|certNone|noData|nodata|vd\.none|fr\.none|sum\.none|emptyN|emptyWord|rs\.empty|seen\.none|noProxy|noAgeLimit|noBrewfile|noOrphans|noAnswer|noneYet|noResult|err\.empty|protNone|mode\.none|noDb|pwHint/.test(l))
          bad.push(`${f}:${i + 1}: ${l.trim().slice(0, 120)}`);
        if (/<div className="state"><p className="muted">/.test(l)) bad.push(`${f}:${i + 1}: kotak .state polos`);
      });
    }
    expect(bad).toEqual([]);
  });

  it("the description of an empty state does not repeat its title", () => {
    const bad: string[] = [];
    for (const f of files)
      for (const m of read(f).matchAll(/title(?:=\{|: )t\("([^"]+)"\)\}?,? desc(?:=\{|: )t\("([^"]+)"\)/g))
        for (const l of Object.values(LOCALES)) {
          const [title, desc] = [l.messages[m[1]] ?? "", l.messages[m[2]] ?? ""];
          if (title && desc.startsWith(title.replace(/\.$/, ""))) bad.push(`${f}: ${m[2]}`);
        }
    expect(bad).toEqual([]);
  });

  it("the title of an empty state is not a sentence: no full stop, in every language", () => {
    const messages = Object.values(LOCALES).map((l) => l.messages);
    const bad: string[] = [];
    let n = 0;
    const check = (where: string, title: string) => {
      if (title === "{title}" || title === "title" || title.startsWith("emptyText")) return; // passed on: checked where it is written (MissingPart) or below
      const named = [...title.matchAll(/"([\w.-]+)"/g)].map((m) => m[1]).filter((k) => messages.some((x) => k in x));
      const built = [...title.matchAll(/`([\w.-]+\.)\$\{/g)].flatMap((m) => Object.keys(messages[0]).filter((k) => k.startsWith(m[1])));
      if (named.length + built.length === 0) bad.push(`${where}: cannot tell which text ${title} is`);
      for (const k of [...named, ...built, ...named.map((k) => `${k}.one`)]) for (const x of messages) if (x[k]?.endsWith(".")) bad.push(`${where}: ${k}: ${x[k]}`);
      n++;
    };
    check("ui.tsx (State without emptyState)", `t("state.nodata")`);
    for (const f of files) {
      const s = read(f);
      const walkAst = (x: any): void => {
        if (Array.isArray(x)) return x.forEach(walkAst);
        if (!x || typeof x !== "object") return;
        const text = (y: any) => s.slice(y.start, y.end);
        const where = () => `${f}:${s.slice(0, x.start).split("\n").length}`;
        if (x.type === "JSXElement" && ["EmptyState", "MissingPart"].includes(x.openingElement.name.name)) {
          const title = x.openingElement.attributes.find((a: any) => a.name?.name === "title");
          if (title) check(where(), text(title.value));
        }
        if (x.type === "ObjectExpression") {
          const prop = (k: string) => x.properties.find((p: any) => p.key?.name === k)?.value;
          if (prop("kind") && prop("title") && /^"(ok|start|off|search)"$/.test(text(prop("kind")))) check(where(), text(prop("title")));
        }
        for (const k of Object.keys(x)) if (k !== "type") walkAst(x[k]);
      };
      walkAst(parseAst(s, { lang: "tsx" }).body);
    }
    expect(n).toBeGreaterThan(110);
    expect(bad).toEqual([]);
  });

  it("an empty search always has a way out: ListEmpty gets lv, EmptySearch gets onClear", () => {
    const bad: string[] = [];
    for (const f of files) {
      read(f).split("\n").forEach((l, i) => {
        if (/<ListEmpty\b/.test(l) && !/<ListEmpty[^>]*\blv=\{/.test(l)) bad.push(`${f}:${i + 1}`);
        if (/<EmptySearch\b/.test(l) && !/<EmptySearch[^>]*\bonClear=\{/.test(l)) bad.push(`${f}:${i + 1}`);
      });
    }
    expect(bad).toEqual([]);
  });

  it("the EmptyState styles are in styles.css, use the existing color tokens, and have no mandatory animation", () => {
    const css = read("src/styles.css");
    for (const c of ["es", "es-ok", "es-search", "es-off", "es-ic", "es-main", "es-title", "es-desc", "es-act", "es-compact"]) expect(css, c).toMatch(new RegExp(`\\.${c}\\b[^{]*\\{`));
    const block = css.split("\n").filter((l) => /^\.es\b|^\.es-|\.es-compact|\.card > \.es/.test(l)).join("\n");
    expect(block).not.toMatch(/animation|transition/);
    expect(block).toMatch(/var\(--ok\)/);
    expect(block).toMatch(/var\(--warn\)/);
  });

  it("compact variant: the action button on the right of the row, no width limit on the text (the button does not 'float in the middle' of a wide card)", () => {
    const css = read("src/styles.css");
    const rule = (sel: string) => (css.match(new RegExp(`^${sel.replace(/[.]/g, "\\.")}\\s*\\{([^}]*)\\}`, "m")) ?? ["", ""])[1];
    expect(rule(".es-compact .es-act")).toMatch(/margin-left:\s*auto/);
    expect(rule(".es-compact .es-act")).toMatch(/justify-content:\s*flex-end/);
    expect(rule(".es-compact .es-main")).toMatch(/max-width:\s*none/);
  });

  it("EmptyState component: icon aria-hidden, title <p> (not a heading), role=status only for ok/search", () => {
    const src = read("src/features/ui/EmptyState.tsx");
    expect(src).toMatch(/className="es-ic" aria-hidden="true"/);
    expect(src).toMatch(/<p className="es-title">/);
    expect(src).not.toMatch(/<h[1-6]/);
    expect(src).toMatch(/kind === "ok" \|\| kind === "search"/);
  });
});
