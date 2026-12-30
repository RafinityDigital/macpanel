/// <reference types="node" />
import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { LOCALES } from "./index";

const DIR = { id: "../docs/guide", en: "../docs/guide/en" } as const;
const read = (lang: keyof typeof DIR, chapter: string) => readFileSync(`${DIR[lang]}/${chapter}`, "utf8");
const chapters = readdirSync(DIR.id).filter((f) => f.endsWith(".md"));

/** What kind of line it is; the text itself differs per language. */
const shape = (text: string) => text.split("\n").map((l) => /^(#+ |\s*- |\d+\. |\||```)/.exec(l)?.[1] ?? (l ? "text" : ""));

describe("user guide", () => {
  it.each(chapters)("%s: every heading, list item and table row exists in both languages", (chapter) => {
    expect(shape(read("en", chapter))).toEqual(shape(read("id", chapter)));
  });

  it("the menu map names every menu of the panel, in its group and in the order of the menu", () => {
    let group = "";
    const items: [string, string][] = [];
    for (const m of readFileSync("src/App.tsx", "utf8").matchAll(/\{ tk: "(nav\.\w+\.group)"|\{ id: "[a-z]+", tk: "(nav\.\w+)", icon:/g)) {
      if (m[1]) group = m[1];
      else items.push([group, m[2]]);
    }
    expect(items.length).toBeGreaterThan(15);
    for (const lang of ["id", "en"] as const) {
      const msgs = LOCALES[lang].messages;
      const groups = new Set(items.map(([g]) => msgs[g]));
      const rows = read(lang, "01-pengenalan.md").split("\n").map((l) => l.split("|").map((c) => c.trim())).filter((c) => c.length === 5 && groups.has(c[1]));
      expect(rows.map((c) => [c[1], c[2]])).toEqual(items.map(([g, k]) => [msgs[g], msgs[k]]));
    }
  });
});
