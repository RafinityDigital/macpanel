import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

// `.kv > div` (0,1,1) mengalahkan `.kv-row` (0,1,0). Selama kolomnya ditulis di selektor yang kalah, tombol salin jatuh ke baris sendiri
// di semua lebar, dan tidak ada tes tampilan yang melihatnya.
it("baris kredensial: aturan kolomnya memakai .kv > .kv-row", () => {
  const css = readFileSync("src/styles.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const sel = [...css.matchAll(/([^{};]*\.kv-row)\s*\{[^}]*grid-template-columns/g)].map((m) => m[1].trim());
  expect(sel.length).toBeGreaterThan(0);
  expect(sel.filter((s) => s !== ".kv > .kv-row")).toEqual([]);
});
