import { describe, expect, it } from "vitest";
import type { JobRowInfo } from "../../jobs";
import { countByTab, defaultTab, filterByTab, JOB_TABS, mergeJobs, tabOf } from "./jobsModel";

const row = (id: number, status: string): JobRowInfo => ({ id, at: id, started: id, ended: 0, action: "a", status: status as JobRowInfo["status"], user: "u", code: 0, size: 0 });

describe("tab proses", () => {
  it("every known status has a tab; terputus goes to gagal; an unknown one goes to no tab", () => {
    expect(["berjalan", "antre", "ok", "gagal", "terputus", "timeout", "sebagian"].map(tabOf)).toEqual(["berjalan", "antre", "selesai", "gagal", "gagal", "timeout", "gagal"]);
    expect(tabOf("aneh")).toBeNull();
    expect(JOB_TABS[0]).toBe("all");
  });
  it("the filter and the counts agree, and the tabs add up to all", () => {
    const rows = [row(1, "ok"), row(2, "gagal"), row(3, "terputus"), row(4, "berjalan"), row(5, "antre"), row(6, "timeout"), row(7, "ok")];
    const c = countByTab(rows);
    expect(c).toEqual({ all: 7, berjalan: 1, antre: 1, selesai: 2, gagal: 2, timeout: 1 });
    for (const t of JOB_TABS) expect(filterByTab(rows, t)).toHaveLength(c[t]);
    expect(filterByTab(rows, "gagal").map((r) => r.id)).toEqual([2, 3]);
    expect(c.berjalan + c.antre + c.selesai + c.gagal + c.timeout).toBe(c.all);
  });
  it("filterByTab does not change its input", () => {
    const rows = [row(1, "ok")];
    filterByTab(rows, "all").pop();
    expect(rows).toHaveLength(1);
  });
  it("mergeJobs: newest first, active jobs override the history, no duplicates", () => {
    const m = mergeJobs([row(2, "berjalan"), row(1, "antre")], [row(3, "ok"), row(2, "terputus"), row(0, "ok")]);
    expect(m.map((r) => r.id)).toEqual([3, 2, 1, 0]);
    expect(m.find((r) => r.id === 2)?.status).toBe("berjalan");
  });
  it("defaultTab", () => {
    expect(defaultTab({ all: 3, berjalan: 1, antre: 2, selesai: 0, gagal: 0, timeout: 0 })).toBe("berjalan");
    expect(defaultTab({ all: 3, berjalan: 0, antre: 2, selesai: 0, gagal: 0, timeout: 0 })).toBe("antre");
    expect(defaultTab({ all: 3, berjalan: 0, antre: 0, selesai: 3, gagal: 0, timeout: 0 })).toBe("all");
  });
});
