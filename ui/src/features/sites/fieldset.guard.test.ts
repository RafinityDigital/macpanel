import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

// <fieldset> tanpa aturan border memakai bingkai bawaan browser, yang tidak mengikuti satu pun dari tujuh gaya panel.
const tsx = (d: string): string[] => readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? tsx(join(d, e.name)) : e.name.endsWith(".tsx") && !e.name.includes(".test.") ? [join(d, e.name)] : []));

it("setiap <fieldset> punya kelas yang mengatur bingkainya", () => {
  const css = readFileSync("src/styles.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const styled = new Set([...css.matchAll(/([^{}]+)\{[^}]*\bborder:/g)].flatMap((m) => [...m[1].matchAll(/\.([\w-]+)\s*(?=,|$)/g)].map((c) => c[1])));
  const sets = tsx("src").flatMap((f) => [...readFileSync(f, "utf8").matchAll(/<fieldset([^>]*)>/g)].map((m) => ({ f, cls: /className="([^"]+)"/.exec(m[1])?.[1] ?? "" })));
  expect(sets.length).toBeGreaterThan(3);
  expect(sets.filter((s) => !s.cls.split(/\s+/).some((c) => styled.has(c))).map((s) => `${s.f}: ${s.cls || "(tanpa kelas)"}`)).toEqual([]);
});
