import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const walk = (d: string): string[] => readdirSync(d).flatMap((n) => (statSync(join(d, n)).isDirectory() ? walk(join(d, n)) : n.endsWith(".tsx") && !n.includes("test") ? [join(d, n)] : []));

describe("consistent loading state", () => {
  it("no loose 'Memuat…' text outside Skeleton (use <Skeleton/> or State loading)", () => {
    const bad: string[] = [];
    for (const f of walk("src")) {
      readFileSync(f, "utf8").split("\n").forEach((l, i) => {
        if (/Memuat…/.test(l) && !/busy|Muat \$\{|className="sr"/.test(l)) bad.push(`${f}:${i + 1}`);
      });
    }
    expect(bad).toEqual([]);
  });
  it("a skeleton without a card uses its own card style; inside a card/dialog that is stripped", () => {
    const css = readFileSync("src/styles.css", "utf8");
    expect(css).toMatch(/\.sk-wrap \{[^}]*border: 1px solid var\(--line\)/);
    expect(css).toMatch(/\.card \.sk-wrap, \.modal \.sk-wrap[^{]*\{[^}]*border: 0/);
  });
  it("a loading State always shows a skeleton, even if its children are empty ({data && ...})", () => {
    const src = readFileSync("src/ui.tsx", "utf8");
    expect(src).not.toMatch(/loading && !children\) return null/);
  });
});
