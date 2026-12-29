import type { U } from "./model";

export const DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"] as const;
export type Day = (typeof DAYS)[number];

export interface AutoItem {
  name: string;
  from: string;
  to: string;
  reason?: string;
  why?: string;
  names?: string[];
}

export interface AutoRun {
  id: number;
  at: number;
  ended: number;
  late: boolean;
  mode: string;
  result: "ok" | "failed" | "gave_up";
  why: string;
  installed: AutoItem[];
  skipped: AutoItem[];
  failed: AutoItem | null;
  errors: string[];
}

/** GET /api/updates/auto (macpanel update auto status --json). */
export interface AutoStatus {
  enabled: boolean;
  mode: "install" | "notify";
  every: "weekly" | "daily";
  day: Day;
  time: string;
  now: number;
  state: "off" | "on" | "running" | "waiting_network" | "postponed" | "catching_up" | "broken";
  next: number;
  missed: number;
  retry: number;
  waiting: string[];
  waiting_why: string;
  hold: { at: number; name: string } | null;
  last: AutoRun | null;
  backup_ok: boolean;
  log: string;
}

type T = (key: string, args?: Record<string, string | number>) => string;

/** Why a package is not installed automatically, as a sentence fragment. Unknown code = "not recognized". */
export function reasonText(t: T, reason: string | undefined, names: readonly string[] = []): string {
  const key = `ops.au.r.${reason || "unknown"}`;
  const s = t(key, { names: names.join(", ") });
  return s === key ? t("ops.au.r.unknown") : s;
}

/** Groups the skipped ones by reason (same text = one row), so that 20 packages do not become 20 sentences. */
export function groupSkipped(t: T, items: readonly AutoItem[]): { why: string; items: AutoItem[] }[] {
  const m = new Map<string, AutoItem[]>();
  for (const i of items) {
    const why = reasonText(t, i.reason, i.names);
    m.set(why, [...(m.get(why) ?? []), i]);
  }
  return [...m].map(([why, list]) => ({ why, items: list }));
}

/** The sentence below the package name while automatic installation is on; "" when there is nothing to say.
 *  paused = even the safe ones will not be installed (held after a failure, or no new backup yet). */
export function rowNote(t: T, u: U, paused: "" | "hold" | "backup" = ""): string {
  if (u.auto && paused) return t("ops.up.autoNo", { why: reasonText(t, paused) });
  if (u.auto) return u.auto_names?.length ? t("ops.up.autoYesWith", { names: u.auto_names.join(", ") }) : t("ops.up.autoYes");
  // A held row already explains its own reason.
  if (u.blocked_libs?.length || u.needs?.length || !u.auto_reason) return "";
  return t("ops.up.autoNo", { why: reasonText(t, u.auto_reason, u.auto_names) });
}

/** One sentence about the result of the last run. */
export function runText(t: T, r: AutoRun): string {
  if (r.result === "gave_up") return t(`ops.au.resGave.${["network", "busy", "services"].includes(r.why) ? r.why : "busy"}`);
  const n = t("ops.au.res", { ok: r.installed.length, skip: r.skipped.length });
  if (r.result === "failed") return `${t("ops.au.resFail")}. ${n}`;
  return r.installed.length + r.skipped.length === 0 ? t("ops.au.resNone") : n;
}
