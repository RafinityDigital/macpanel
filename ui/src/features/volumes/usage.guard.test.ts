import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const css = readFileSync(new URL("../../styles.css", import.meta.url), "utf8");

describe("daftar pemakaian", () => {
  // Di ponsel tidak ada tooltip: "wwwroot/situs-a…" dua kali tidak bisa dibedakan.
  it("nama folder dibungkus, tidak dipotong dengan elipsis", () => {
    const rules = [...css.matchAll(/([^{}]*\.urow-name[^{}]*)\{([^}]*)\}/g)].map((m) => m[2]);
    expect(rules.length).toBeGreaterThan(0);
    expect(rules.join(" ")).toMatch(/overflow-wrap:\s*anywhere/);
    expect(rules.join(" ")).not.toMatch(/ellipsis|nowrap/);
  });
});
