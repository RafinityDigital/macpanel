import type { JobRowInfo } from "../../jobs";

/** Job tabs: one choice at a time. "terputus" and "sebagian" (partly succeeded) are merged into Failed (the chip in the row still names the real status). */
export const JOB_TABS = ["all", "berjalan", "antre", "selesai", "gagal", "timeout"] as const;
export type JobTab = (typeof JOB_TABS)[number];

export function tabOf(status: string): Exclude<JobTab, "all"> | null {
  switch (status) {
    case "berjalan":
      return "berjalan";
    case "antre":
      return "antre";
    case "ok":
      return "selesai";
    case "gagal":
    case "terputus":
    case "sebagian":
      return "gagal";
    case "timeout":
      return "timeout";
  }
  return null;
}

export function filterByTab<T extends Pick<JobRowInfo, "status">>(rows: readonly T[], tab: JobTab): T[] {
  return tab === "all" ? rows.slice() : rows.filter((r) => tabOf(r.status) === tab);
}

export function countByTab(rows: readonly Pick<JobRowInfo, "status">[]): Record<JobTab, number> {
  const c: Record<JobTab, number> = { all: rows.length, berjalan: 0, antre: 0, selesai: 0, gagal: 0, timeout: 0 };
  for (const r of rows) {
    const t = tabOf(r.status);
    if (t) c[t]++;
  }
  return c;
}

/** Merges the active jobs (always included, even old ones) with the recent history; a duplicate id is taken from the active ones (fresher). Newest first. */
export function mergeJobs(active: readonly JobRowInfo[], recent: readonly JobRowInfo[]): JobRowInfo[] {
  const byId = new Map<number, JobRowInfo>();
  for (const r of recent) byId.set(r.id, r);
  for (const r of active) byId.set(r.id, r);
  return [...byId.values()].sort((a, b) => b.id - a.id);
}

/** The tab that opens first: Running when something is running, then Queued, otherwise All. */
export function defaultTab(c: Record<JobTab, number>): JobTab {
  return c.berjalan > 0 ? "berjalan" : c.antre > 0 ? "antre" : "all";
}
