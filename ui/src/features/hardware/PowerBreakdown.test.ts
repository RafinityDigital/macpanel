import { describe, expect, it } from "vitest";
import { powerParts } from "./PowerBreakdown";

describe("powerParts", () => {
  const real = { chip: 1.18, dc_in: 8.81, system: 8.1, cpu: 0.7, gpu: 0.06, ane: 0, ram: 0.18 };
  it("measured components + the rest of the system power, as percentages of the system power", () => {
    const r = powerParts(real);
    expect(r.map((x) => x.key)).toEqual(["cpu", "gpu", "ane", "ram", "other"]);
    expect(r.at(-1)!.w).toBeCloseTo(8.1 - 0.94);
    expect(r.reduce((a, x) => a + x.pct, 0)).toBeCloseTo(100);
  });
  it("an unreadable component is skipped, not counted as 0", () => {
    expect(powerParts({ ...real, gpu: null, ane: undefined }).map((x) => x.key)).toEqual(["cpu", "ram", "other"]);
  });
  it("without system power or without a breakdown: empty (old data from before the update is not made up)", () => {
    expect(powerParts({ ...real, system: null })).toEqual([]);
    expect(powerParts({ chip: 1, dc_in: 8, system: 8 })).toEqual([]);
    expect(powerParts(null)).toEqual([]);
  });
  it("components add up to more than the system power: the rest is 0, the bar stays at 100%", () => {
    const r = powerParts({ chip: 9, dc_in: 9, system: 5, cpu: 4, gpu: 3, ane: 0, ram: 1 });
    expect(r.at(-1)!.w).toBe(0);
    expect(r.reduce((a, x) => a + x.pct, 0)).toBeCloseTo(100);
  });
});
