import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

const files = (d: string): string[] => readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? files(join(d, e.name)) : [join(d, e.name)]));

it("bagian lipat selalu memakai Fold, supaya semua halaman sama", () => {
  const bad = files(join(__dirname, "../..")).filter((f) => f.endsWith(".tsx") && !f.includes(".test.") && !f.endsWith("Fold.tsx") && readFileSync(f, "utf8").includes("<details"));
  expect(bad).toEqual([]);
});
