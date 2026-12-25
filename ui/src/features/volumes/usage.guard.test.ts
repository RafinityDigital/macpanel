import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const css = readFileSync(new URL("../../styles.css", import.meta.url), "utf8");

describe("usage list", () => {
  // There is no tooltip on a phone: "wwwroot/situs-a…" twice cannot be told apart.
  it("folder names wrap, they are not cut off with an ellipsis", () => {
    const rules = [...css.matchAll(/([^{}]*\.urow-name[^{}]*)\{([^}]*)\}/g)].map((m) => m[2]);
    expect(rules.length).toBeGreaterThan(0);
    expect(rules.join(" ")).toMatch(/overflow-wrap:\s*anywhere/);
    expect(rules.join(" ")).not.toMatch(/ellipsis|nowrap/);
  });
});
