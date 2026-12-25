import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { HIST_TABLES, MIN_AUDIT_DAYS, MIN_JOBS_DAYS, parseDays, parseHistInfo } from "./model";
import en from "../../i18n/locales/parts/ops.en";
import id from "../../i18n/locales/parts/ops.id";

const t = (over: object = {}) => ({ id: "audit", rows: 3, oldest: 5, keep_days: 365, min_days: 90, keep_min: 1000, editable: true, ...over });
const ok = (over: object = {}) => ({ db_bytes: 10, wal_bytes: 5, max_days: 3650, audit_days: 365, jobs_days: 90, tables: [t()], ...over });

describe("parseDays", () => {
  it("accepts whole numbers within the limits, rejects everything else", () => {
    expect(parseDays("90", 90, 3650)).toBe(90);
    expect(parseDays("3650", 90, 3650)).toBe(3650);
    expect(parseDays("89", 90, 3650)).toBeNull();
    expect(parseDays("3651", 90, 3650)).toBeNull();
    for (const bad of ["", " 90", "90 ", "9e2", "1e3", "90.5", "-90", "+90", "0x5A", "abc", "０９０", "123456", "90\n"]) expect(parseDays(bad, 1, 99999)).toBeNull();
    expect(MIN_AUDIT_DAYS).toBe(90);
    expect(MIN_JOBS_DAYS).toBe(7);
  });
});

describe("parseHistInfo", () => {
  it("accepts the right shape and rejects a wrong one without guessing", () => {
    expect(parseHistInfo(ok())).toEqual(ok());
    for (const bad of [null, undefined, "x", 1, {}, ok({ tables: {} }), ok({ db_bytes: "10" }), ok({ max_days: NaN }), ok({ tables: [t({ rows: "3" })] }), ok({ tables: [t({ editable: "ya" })] }), ok({ tables: [t({ id: 5 })] }), ok({ tables: [null] }), ok({ audit_days: undefined })]) {
      expect(parseHistInfo(bad)).toBeNull();
    }
  });
  it("the table names are exactly those in internal/store/histstats.go and have en + id translations", () => {
    const go = readFileSync(new URL("../../../../internal/store/histstats.go", import.meta.url), "utf8");
    const m = go.match(/histTables = \[\]struct\{ Table, Col string \}\{([^}]*(?:\}[^}]*)*?)\}\n/);
    const names = [...(m?.[1] ?? "").matchAll(/\{"([a-z]+)", "[a-z]+"\}/g)].map((x) => x[1]);
    expect(names.length).toBeGreaterThan(0);
    expect([...names].sort()).toEqual([...HIST_TABLES].sort());
    for (const n of HIST_TABLES) {
      expect(Object.keys(en)).toContain(`ops.hist.t.${n}`);
      expect(Object.keys(id)).toContain(`ops.hist.t.${n}`);
    }
  });
});
