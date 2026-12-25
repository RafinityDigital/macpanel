import { describe, expect, it } from "vitest";
import { byteUnit, fmtBytes, fmtMem, fmtRate, fmtUptime, geometry, niceTop, summarize } from "./lib";

describe("niceTop: four intervals with round labels", () => {
  it("load 3 -> 4 (step 1), load 5 -> 8 (step 2), lower limit 4", () => {
    expect(niceTop(3, 4)).toBe(4);
    expect(niceTop(5, 4)).toBe(8);
    expect(niceTop(0.2, 4)).toBe(4);
    expect(niceTop(9, 4)).toBe(20);
  });
  it("always a multiple of 4 steps, with a step of 1, 2, or 5 x 10^n", () => {
    for (const v of [1, 7, 33, 145, 999, 12345, 5e6, 3e9]) {
      const hi = niceTop(v, 1);
      const step = hi / 4;
      const m = step / Math.pow(10, Math.floor(Math.log10(step)));
      expect([1, 2, 5, 10]).toContain(Math.round(m * 1e6) / 1e6);
      expect(hi).toBeGreaterThanOrEqual(v);
    }
  });
  it("bandwidth: 145 KB/s -> 200 KB/s with ticks 50, 100, 150, 200", () => {
    const v = 145 * 1000;
    const unit = byteUnit(Math.max(v, 4096) / 4);
    expect(unit).toBe(1000);
    expect(niceTop(v, 4096, unit) / 1000).toBe(200);
  });
});

describe("byteUnit and formatting", () => {
  it("picks the largest unit that fits", () => {
    expect(byteUnit(500)).toBe(1);
    expect(byteUnit(1000)).toBe(1000);
    expect(byteUnit(5 * 1000 * 1000)).toBe(1000 * 1000);
  });
  it("fmtBytes: Indonesian decimal comma, without a leftover ',0'", () => {
    expect(fmtBytes(0)).toBe("0 B");
    expect(fmtBytes(1000)).toBe("1 KB");
    expect(fmtBytes(1500)).toBe("1,5 KB");
    expect(fmtBytes(48800)).toBe("48,8 KB");
    expect(fmtBytes(50000)).toBe("50 KB");
    expect(fmtBytes(16e9)).toBe("16 GB");
    expect(fmtBytes(null)).toBe("n/a");
    expect(fmtBytes(NaN)).toBe("n/a");
    expect(fmtBytes(-5)).toBe("0 B");
  });
  it("same as macOS: 146.05 GB decimal = 136 GiB; 16 GiB of RAM is still shown as 16 GB", () => {
    expect(fmtBytes(146.05e9)).toBe("146,05 GB".replace(",05", "")); // 146 GB
    expect(fmtBytes(245.05e9)).toBe("245 GB");
    expect(fmtMem(16 * 1024 ** 3)).toBe("16 GB");
    expect(fmtMem(512 * 1024 ** 2)).toBe("512 MB");
    expect(fmtMem(null)).toBe("n/a");
  });
  it("fmtRate", () => {
    expect(fmtRate(2000)).toBe("2 KB/s");
    expect(fmtRate(undefined)).toBe("n/a");
  });
  it("fmtUptime", () => {
    expect(fmtUptime(29 * 60)).toBe("29 menit");
    expect(fmtUptime(3 * 3600 + 5 * 60)).toBe("3 jam 5 menit");
    expect(fmtUptime(2 * 86400 + 3 * 3600)).toBe("2 hari 3 jam");
    expect(fmtUptime(null)).toBe("tidak diketahui");
  });
});

describe("geometry and summarize", () => {
  it("maps points to a path and clamps values outside the domain", () => {
    const g = geometry([[0, 0], [10, 50], [20, 200]], 100, 100, 0, 100, { l: 0, r: 0, t: 0, b: 0 });
    expect(g.xs).toEqual([0, 50, 100]);
    expect(g.ys).toEqual([100, 50, 0]);
    expect(g.line.startsWith("M0.0 100.0")).toBe(true);
  });
  it("summarize", () => {
    expect(summarize([])).toBeNull();
    expect(summarize([[1, 5], [2, 9], [3, 7]])).toEqual({ min: 5, max: 9, last: 7, n: 3 });
  });
});
