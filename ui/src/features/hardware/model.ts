import type { PowerNow } from "./PowerBreakdown";
import { decimalSep, t } from "../../i18n";
import { errMsg } from "../../serverText";

/** Age in seconds -> "N seconds ago" or "N minutes ago". */
const agoShort = (age: number) => (age < 60 ? t("fmt.ago", { span: t("fmt.sec", { n: Math.floor(age) }) }) : t("fmt.ago", { span: t("fmt.min", { n: Math.floor(age / 60) }) }));
// Types and pure logic for the hardware (temperature, fan, power, memory pressure, SSD).
// The thresholds come from the server (/api/hw "thresholds"), so the labels on the screen and the alerts on the server cannot differ.

export interface HwSnapshot {
  at: number;
  source: "macmon" | "netdata" | "none";
  temps: Partial<Record<"cpu" | "gpu" | "ssd" | "memory" | "ambient", number>>;
  fan: { rpm: number; max: number | null } | null;
  power: PowerNow | null;
  mem: { pressure_pct: number | null; swap_used_mb: number | null; swap_total_mb: number | null } | null;
  thermal: { speed_limit: number; throttled: boolean } | null;
  errors: string[];
}

export interface HwSsd {
  name: string;
  solid_state: boolean;
  smart: string;
  total: number;
  free: number;
  wear: string;
  at: number;
}

export interface HwForecast {
  ok: boolean;
  reason?: string;
  pct_per_day: number;
  gb_per_day?: number;
  days_to_full?: number;
  r2: number;
  span_days: number;
}

export type Pt = [number, number];

export interface HwData {
  now: HwSnapshot | null;
  stale: boolean;
  ssd: HwSsd | null;
  forecast: HwForecast;
  range: string;
  bucket: number;
  interval: number;
  series: Record<string, Pt[]>;
  peak: Record<string, number>;
  samples: number;
  throttled_samples: number;
  thresholds: { cpu_warn: number; cpu_bad: number; ssd_warn: number; ssd_bad: number; press_warn: number; press_bad: number; swap_mb: number };
}

export type Tone = "ok" | "warn" | "bad" | "mute";
export interface Status {
  tone: Tone;
  text: string;
}

/** Indonesian decimal comma. null or NaN shows as "n/a": no made-up numbers. */
export function num(v: number | null | undefined, digits = 0): string {
  if (v == null || !Number.isFinite(v)) return t("fmt.na");
  return v.toFixed(digits).replace(".", decimalSep());
}

export const fmtTemp = (v: number | null | undefined) => (v == null || !Number.isFinite(v) ? t("fmt.na") : `${num(v, 0)} °C`);

export function levelStatus(v: number | null | undefined, warn: number, bad: number, labels = { ok: t("system.hw.lv.ok"), warn: t("system.hw.lv.warn"), bad: t("system.hw.lv.bad") }): Status {
  if (v == null || !Number.isFinite(v)) return { tone: "mute", text: t("system.hw.unreadable") };
  if (v >= bad) return { tone: "bad", text: labels.bad };
  if (v >= warn) return { tone: "warn", text: labels.warn };
  return { tone: "ok", text: labels.ok };
}

export const tempStatus = (v: number | null | undefined, warn: number, bad: number) => levelStatus(v, warn, bad);

export const pressureStatus = (v: number | null | undefined, warn: number, bad: number) => levelStatus(v, warn, bad, { ok: t("system.hw.lv.ok"), warn: t("system.hw.lv.high"), bad: t("system.hw.lv.vhigh") });

export function smartStatus(smart: string | null | undefined): Status {
  switch (smart) {
    case "Verified":
      return { tone: "ok", text: t("system.hw.sm.ok") };
    case "Not Supported":
      return { tone: "mute", text: t("system.hw.sm.unsupported") };
    case "":
    case null:
    case undefined:
      return { tone: "mute", text: t("system.hw.sm.unknown") };
    default:
      return { tone: "bad", text: t("system.hw.sm.bad") };
  }
}

export function throttleStatus(th: HwSnapshot["thermal"]): Status {
  if (!th) return { tone: "mute", text: t("system.hw.unreadable") };
  return th.throttled ? { tone: "bad", text: t("system.hw.th.limited", { n: th.speed_limit }) } : { tone: "ok", text: t("system.hw.th.free") };
}

/** Fan: percent of the upper limit when that limit is known. 0 rpm is still a real number (the fan of a Mac mini may stop when it is cool). */
export function fanText(f: HwSnapshot["fan"]): string {
  if (!f) return t("fmt.na");
  if (f.max && f.max > 0) return t("system.hw.fanPct", { rpm: f.rpm, pct: Math.round((f.rpm / f.max) * 100), max: f.max });
  return `${f.rpm} rpm`;
}

/** Overall state of the data: shown at the top of the card, so that stale numbers or a fallback source do not read as normal. */
export function freshness(d: HwData | null, nowSec: number): { tone: Tone; text: string } {
  if (!d || !d.now) return { tone: "mute", text: t("system.hw.fr.none") };
  const age = Math.max(0, nowSec - d.now.at);
  if (d.stale) return { tone: "warn", text: t("system.hw.fr.stale", { ago: t("fmt.ago", { span: t("fmt.min", { n: Math.floor(age / 60) }) }) }) };
  if (d.now.source === "none") return { tone: "warn", text: errMsg(d.now.errors[d.now.errors.length - 1] ?? "") || t("system.hw.fr.nosrc") };
  if (d.now.source === "netdata") return { tone: "warn", text: t("system.hw.fr.netdata") };
  return { tone: "ok", text: t("system.hw.fr.ok", { ago: agoShort(age) }) };
}

/** The sentence for the disk forecast. It never shows a number when there is not enough data yet. */
/** Forecast reason from the server (Indonesian text) -> translation key; an unknown reason is used as it is. */
export const FC_REASONS: Record<string, string> = {
  "data belum cukup (butuh minimal 24 jam)": "system.hw.fc.r.few",
  "data tidak valid": "system.hw.fc.r.bad",
  "stabil atau menurun": "system.hw.fc.r.flat",
  "lebih dari 10 tahun": "system.hw.fc.r.far",
};
export const fcReason = (r: string) => (FC_REASONS[r] ? t(FC_REASONS[r]) : r);

export function forecastText(f: HwForecast): { tone: Tone; text: string } {
  if (!f.ok) return { tone: "mute", text: f.reason ? fcReason(f.reason) : t("system.hw.fc.nodata") };
  const rate = t("system.hw.fc.rate", { pct: num(f.pct_per_day, 2) }) + (f.gb_per_day != null ? t("system.hw.fc.rateGb", { gb: num(f.gb_per_day, 1) }) : "");
  if (f.days_to_full == null) return { tone: "ok", text: f.reason ? t("system.hw.fc.usage", { reason: fcReason(f.reason), rate }) : t("system.hw.fc.trend", { rate }) };
  const low = f.r2 < 0.5 ? t("system.hw.fc.low") : "";
  const tone: Tone = f.r2 >= 0.5 && f.days_to_full < 3 ? "bad" : f.r2 >= 0.5 && f.days_to_full < 14 ? "warn" : "ok";
  return { tone, text: t("system.hw.fc.full", { rate, n: Math.round(f.days_to_full) }) + low };
}

/** One-sentence conclusion from several statuses. An "unreadable" status does not count as healthy. */
export function verdict(rows: Status[]): Status {
  const bad = rows.filter((r) => r.tone === "bad").length;
  const warn = rows.filter((r) => r.tone === "warn").length;
  const ok = rows.filter((r) => r.tone === "ok").length;
  if (bad) return { tone: "bad", text: t("system.hw.vd.bad", { n: bad }) };
  if (warn) return { tone: "warn", text: t("system.hw.vd.warn", { n: warn }) };
  if (ok === 0) return { tone: "mute", text: t("system.hw.vd.none") };
  return { tone: "ok", text: rows.some((r) => r.tone === "mute") ? t("system.hw.vd.partial") : t("system.hw.vd.ok") };
}

/** Site certificates: the smallest number of days left. Same thresholds as the server alert (under 14 days = attention, 0 or less = important). */
export function certStatus(minDays: number | null | undefined): Status {
  if (minDays == null || !Number.isFinite(minDays)) return { tone: "mute", text: t("system.hw.cert.none") };
  if (minDays <= 0) return { tone: "bad", text: t("system.hw.cert.expired") };
  if (minDays < 14) return { tone: "warn", text: t("system.hw.cert.soon") };
  return { tone: "ok", text: t("system.hw.safe") };
}

export interface BackupInfo {
  at: number;
  count: number;
  local_only: boolean;
  name: string;
  auto?: boolean;
  every_days?: number;
  /** The last backup that was not made for an update; missing = there is none. */
  regular_at?: number;
}

/** The limit for "Overdue", same as backupStaleSeconds on the server: 36 hours, or the interval of its schedule plus 12 hours. */
const staleHours = (b: BackupInfo) => (b.auto && (b.every_days ?? 1) > 1 ? b.every_days! * 24 + 12 : 36);

/** Backup: its age and honesty about its location. A copy on the same disk is not a full backup, so local_only never simply shows "OK". */
export function backupStatus(b: BackupInfo | null | undefined, nowSec: number): { st: Status; text: string } {
  if (!b) return { st: { tone: "warn", text: t("system.hw.bk.none") }, text: t("system.hw.bk.noneText") };
  const hours = Math.max(0, Math.floor((nowSec - b.at) / 3600));
  const age = hours < 1 ? t("system.hw.bk.lt1") : hours < 48 ? t("fmt.ago", { span: t("fmt.hour", { n: hours }) }) : t("fmt.ago", { span: t("fmt.day", { n: Math.floor(hours / 24) }) });
  const where = b.local_only ? ` ${t("system.hw.bk.localNote")}` : "";
  if (hours > staleHours(b)) return { st: { tone: "warn", text: t("system.hw.bk.old") }, text: t("system.hw.bk.last", { age }) + where };
  // The same as TurnAt on the server: a backup for an update does not take the turn of the schedule.
  if (b.auto && b.regular_at && Math.floor((nowSec - b.regular_at) / 3600) > staleHours(b)) return { st: { tone: "warn", text: t("system.hw.bk.old") }, text: t("system.hw.bk.sched") + where };
  if (b.local_only) return { st: { tone: "warn", text: t("system.hw.bk.localOnly") }, text: t("system.hw.bk.last", { age }) + where };
  return { st: { tone: "ok", text: t("system.hw.safe") }, text: t("system.hw.bk.last", { age }) };
}

/** Extra temperature sensors that really have data in this range (memory, ambient). No data = not drawn, instead of an empty line. */
export function extraTemps(series: Record<string, Pt[] | undefined>): ("memory" | "ambient")[] {
  return (["memory", "ambient"] as const).filter((k) => (series[k]?.length ?? 0) > 0);
}

/** Does at least one series have points? Used so that a new chart shows "still collecting" instead of empty axes. */
export function hasPts(...lists: (Pt[] | undefined)[]): boolean {
  return lists.some((l) => (l?.length ?? 0) > 0);
}
