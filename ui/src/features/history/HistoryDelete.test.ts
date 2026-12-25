import { describe, expect, it } from "vitest";
import { dayStart, isFailed } from "./HistoryDelete";

describe("dayStart", () => {
  const now = Math.floor(new Date(2026, 11, 12, 15, 0).getTime() / 1000);
  it("start of the local day, only for today or earlier", () => {
    expect(dayStart("2026-12-01", now)).toBe(Math.floor(new Date(2026, 11, 1).getTime() / 1000));
    expect(dayStart("2026-12-12", now)).toBe(Math.floor(new Date(2026, 11, 12).getTime() / 1000));
    expect(dayStart("2026-12-13", now)).toBeNull();
  });
  it("rejects invalid input", () => {
    for (const v of ["", "2026-13-01", "2026-02-30", "12/01/2026", "2026-1-1", "x"]) expect(dayStart(v, now)).toBeNull();
  });
});

describe("isFailed", () => {
  it("gagal, timeout and terputus count as failed; finished and running ones do not", () => {
    expect(["gagal", "timeout", "terputus", "sebagian"].every(isFailed)).toBe(true);
    expect(["ok", "berjalan", "antre"].some(isFailed)).toBe(false);
  });
});
