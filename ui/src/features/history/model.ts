// Storage of the panel's history: types, input validation and reading the server's response. The real limits are enforced by the server; this is only a mirror
// for quick feedback.

export interface HistTable {
  id: string;
  rows: number;
  oldest: number;
  keep_days: number;
  min_days: number;
  keep_min: number;
  editable: boolean;
}

export interface HistInfo {
  db_bytes: number;
  wal_bytes: number;
  tables: HistTable[];
  max_days: number;
  audit_days: number;
  jobs_days: number;
}

/** Table names that have a translation (a test checks them against internal/store/histstats.go). */
export const HIST_TABLES = ["audit", "jobs", "metrics", "netm", "netq", "hw"] as const;

export const MIN_AUDIT_DAYS = 90;
export const MIN_JOBS_DAYS = 7;

/** A response with the wrong shape counts as unreadable (null), do not guess. */
export function parseHistInfo(v: unknown): HistInfo | null {
  const d = v as HistInfo | null;
  if (!d || !Array.isArray(d.tables) || ![d.db_bytes, d.wal_bytes, d.max_days, d.audit_days, d.jobs_days].every(Number.isFinite)) return null;
  const ok = d.tables.every((t) => t && typeof t.id === "string" && [t.rows, t.oldest, t.keep_days, t.min_days, t.keep_min].every(Number.isFinite) && typeof t.editable === "boolean");
  return ok ? d : null;
}

/** A positive whole number within the limits; otherwise null. No spaces, decimals or scientific notation. */
export function parseDays(raw: string, min: number, max: number): number | null {
  if (!/^\d{1,5}$/.test(raw)) return null;
  const n = Number(raw);
  return n >= min && n <= max ? n : null;
}
