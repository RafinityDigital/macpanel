import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

// `.kv > div` (0,1,1) beats `.kv-row` (0,1,0). As long as the columns are written in the losing selector, the copy button drops to a line of its own at every
// width, and no display test sees it.
it("credential rows: the column rule uses .kv > .kv-row", () => {
  const css = readFileSync("src/styles.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const sel = [...css.matchAll(/([^{};]*\.kv-row)\s*\{[^}]*grid-template-columns/g)].map((m) => m[1].trim());
  expect(sel.length).toBeGreaterThan(0);
  expect(sel.filter((s) => s !== ".kv > .kv-row")).toEqual([]);
});
