import { describe, expect, it } from "vitest";
import { memParts, type MemDetail } from "./MemBreakdown";

const G = 1024 ** 3;
const d = (p: Partial<MemDetail>): MemDetail => ({ app: null, wired: null, compressed: null, cached: null, swap_used: null, swap_total: null, pressure: "", ...p });

describe("memParts", () => {
  it("fixed order and percentages of the total RAM", () => {
    const r = memParts(d({ app: 6 * G, wired: 2 * G, compressed: 1 * G, cached: 4 * G }), 16 * G);
    expect(r.map((x) => x.key)).toEqual(["app", "wired", "compressed", "cached"]);
    expect(r.map((x) => x.pct)).toEqual([37.5, 12.5, 6.25, 25]);
  });
  it("an unreadable value is skipped, not counted as 0", () => {
    expect(memParts(d({ app: 1 * G, cached: null }), 16 * G).map((x) => x.key)).toEqual(["app"]);
  });
  it("the bar never goes over 100%", () => {
    const r = memParts(d({ app: 10 * G, wired: 4 * G, compressed: 2 * G, cached: 8 * G }), 16 * G);
    expect(r.reduce((s, x) => s + x.pct, 0)).toBeCloseTo(100);
    expect(r.at(-1)!.pct).toBe(0);
  });
  it("no data or a total of 0: empty", () => {
    expect(memParts(null, 16 * G)).toEqual([]);
    expect(memParts(d({ app: G }), 0)).toEqual([]);
  });
});
