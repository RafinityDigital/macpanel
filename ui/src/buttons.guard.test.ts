// The main color is for the one main action of a card or a dialog. In a table or a list every row has its own button, so there it would shout once per row.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { parseAst } from "vite";
import { expect, it } from "vitest";

const walk = (d: string): string[] => readdirSync(d).flatMap((n) => (statSync(join(d, n)).isDirectory() ? walk(join(d, n)) : n.endsWith(".tsx") && !/\.test\.|testkit/.test(n) ? [join(d, n)] : []));

function primaryInRows(file: string, s = readFileSync(file, "utf8")): string[] {
  const bad: string[] = [];
  const go = (x: any, row: boolean): void => {
    if (Array.isArray(x)) return x.forEach((y) => go(y, row));
    if (!x || typeof x !== "object") return;
    const tag = x.type === "JSXElement" ? x.openingElement.name.name : "";
    if (row && (tag === "button" || tag === "a")) {
      const c = x.openingElement.attributes.find((a: any) => a.name?.name === "className");
      const cls = c ? s.slice(c.start, c.end) : "";
      if (/btn-primary/.test(cls) && !/i === 0/.test(cls)) bad.push(`${file}:${s.slice(0, x.start).split("\n").length}`); // i === 0: only the first step of a list of steps
    }
    for (const k of Object.keys(x)) if (k !== "type") go(x[k], row || ["tr", "td", "li"].includes(tag));
  };
  go(parseAst(s, { lang: "tsx" }).body, false);
  return bad;
}

it("no main button in the rows of a table or a list", () => {
  expect(walk("src").flatMap((f) => primaryInRows(f))).toEqual([]);
  expect(primaryInRows("x.tsx", `const a = <tr><td><button className="btn btn-sm btn-primary">Pasang</button></td></tr>;`)).toEqual(["x.tsx:1"]);
});
