/** Rencana dari GET /api/updates/plan (lab update plan --json). */
export interface PlanRow {
  name: string;
  from: string;
  to: string;
}

export interface Plan {
  target: string;
  requested: PlanRow[];
  dependents: PlanRow[];
  pinned: PlanRow[];
  restart: string[];
  skipped: { name: string; reason: "major" | "pinned" | "blocked"; blocked_by: string[]; used_by: string[] }[];
  notes: string[];
}

/** Rencana hanya relevan untuk paket Homebrew (formula tunggal dan semua pustaka); npm/mise/seri baru punya alurnya sendiri. */
export const needsPlan = (target: string, source: string): boolean => target === "lib:all" || (source === "homebrew" && !target.includes(":"));

/** Jumlah paket yang berubah menurut rencana: diminta + pin yang ikut + dependent yang ikut diperbarui Homebrew. */
export const planTotal = (p: Plan): number => p.requested.length + p.pinned.length + p.dependents.length;

/** Pin yang dilewati brew (dependent ter-pin yang tidak ikut naik), dari catatan "pinned-skipped:a,b". */
export function pinnedSkipped(p: Plan): string[] {
  const n = p.notes.find((x) => x.startsWith("pinned-skipped:"));
  return n ? n.slice("pinned-skipped:".length).split(",").filter(Boolean) : [];
}
