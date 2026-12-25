import { describe, expect, it } from "vitest";
import { webSummary } from "./PhpVersions";

describe("webSummary", () => {
  it("counts sites per version, sorted, sites without PHP are ignored", () => {
    const sites = [
      { site: "a", version: "8.4" },
      { site: "b", version: "8.3" },
      { site: "c", version: "8.3" },
      { site: "d", version: null },
      { site: "e", version: "8.10" },
    ];
    expect(webSummary(sites)).toEqual([{ version: "8.3", n: 2 }, { version: "8.4", n: 1 }, { version: "8.10", n: 1 }]);
  });
  it("hundreds of sites still give only one compact row per version", () => {
    const many = Array.from({ length: 500 }, (_, i) => ({ site: `s${i}`, version: i % 2 ? "8.3" : "8.4" }));
    expect(webSummary(many)).toEqual([{ version: "8.3", n: 250 }, { version: "8.4", n: 250 }]);
  });
  it("empty", () => {
    expect(webSummary([])).toEqual([]);
  });
});
