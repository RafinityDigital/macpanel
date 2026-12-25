import { t } from "../../i18n";

// Hardware alert thresholds: types, client-side validation (a mirror of the server) and the comparison with the defaults.
// The server still validates again; this only makes errors appear before saving.

export interface Thr {
  cpu_warn: number;
  cpu_bad: number;
  ssd_warn: number;
  ssd_bad: number;
  press_warn: number;
  press_bad: number;
  swap_mb: number;
}

export const THR_FIELDS: { key: keyof Thr; label: string; unit: string }[] = [
  { key: "cpu_warn", get label() { return t("system.thr.f.cpu_warn"); }, unit: "°C" },
  { key: "cpu_bad", get label() { return t("system.thr.f.cpu_bad"); }, unit: "°C" },
  { key: "ssd_warn", get label() { return t("system.thr.f.ssd_warn"); }, unit: "°C" },
  { key: "ssd_bad", get label() { return t("system.thr.f.ssd_bad"); }, unit: "°C" },
  { key: "press_warn", get label() { return t("system.thr.f.press_warn"); }, unit: "%" },
  { key: "press_bad", get label() { return t("system.thr.f.press_bad"); }, unit: "%" },
  { key: "swap_mb", get label() { return t("system.thr.f.swap_mb"); }, unit: "MB" },
];

function pair(name: string, w: number, b: number, lo: number, hi: number): string {
  if (!(w >= lo) || !(b <= hi)) return t("system.thr.range", { name, lo, hi });
  if (!(w < b)) return t("system.thr.order", { name });
  return "";
}

/** "" when valid; otherwise the first error message. Same ranges as the server. */
export function thrError(v: Thr): string {
  const nan = THR_FIELDS.find((f) => !Number.isFinite(v[f.key]));
  if (nan) return t("system.thr.nan", { label: nan.label });
  return pair(t("system.thr.n.cpu"), v.cpu_warn, v.cpu_bad, 40, 120) || pair(t("system.thr.n.ssd"), v.ssd_warn, v.ssd_bad, 40, 110) || pair(t("system.thr.n.press"), v.press_warn, v.press_bad, 30, 100) || (v.swap_mb >= 256 && v.swap_mb <= 65536 ? "" : t("system.thr.swap"));
}

/** Field text -> number; empty or not a number becomes NaN so that thrError rejects it (instead of a silent 0). */
export function parseNum(s: string): number {
  const v = s.trim().replace(",", ".");
  return v === "" ? NaN : Number(v);
}

export const isDefault = (t: Thr, d: Thr): boolean => (Object.keys(d) as (keyof Thr)[]).every((k) => t[k] === d[k]);

/** Only the fields that changed from the saved values, so that the server does not overwrite other fields. */
export function changed(draft: Thr, saved: Thr): Partial<Thr> {
  const out: Partial<Thr> = {};
  for (const k of Object.keys(saved) as (keyof Thr)[]) if (draft[k] !== saved[k]) out[k] = draft[k];
  return out;
}
