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

const PAIRS: [warn: keyof Thr, bad: keyof Thr, lo: number, hi: number][] = [["cpu_warn", "cpu_bad", 40, 120], ["ssd_warn", "ssd_bad", 40, 110], ["press_warn", "press_bad", 30, 100]];

/** What is wrong, per field. Same ranges as the server. */
export function thrErrors(v: Thr): Partial<Record<keyof Thr, string>> {
  const out: Partial<Record<keyof Thr, string>> = {};
  const within = (k: keyof Thr, lo: number, hi: number) => {
    if (!Number.isFinite(v[k])) out[k] = t("system.thr.nan");
    else if (v[k] < lo || v[k] > hi) out[k] = t("form.range", { lo, hi });
  };
  for (const [w, b, lo, hi] of PAIRS) {
    within(w, lo, hi);
    within(b, lo, hi);
    if (!out[w] && !out[b] && v[w] >= v[b]) out[w] = t("system.thr.order");
  }
  within("swap_mb", 256, 65536);
  return out;
}

/** Field text -> number; empty or not a number becomes NaN so that thrErrors rejects it (instead of a silent 0). */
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
