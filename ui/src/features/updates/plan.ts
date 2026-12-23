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
  skipped: { name: string; reason: "major" | "pinned" | "blocked" | "needs"; blocked_by: string[]; used_by: string[]; blocked_libs?: string[]; needs?: string[] }[];
  notes: string[];
  /** Database yang disentuh: tanpa backup, pembaruannya ditolak. */
  databases?: string[];
  /** Bisakah backup dibuat sekarang; loc = nama disk backup. */
  backup?: { ok: boolean; loc: string; last: number };
}

/** Rencana hanya relevan untuk paket Homebrew (formula tunggal, semua pustaka, seri PHP baru); npm dan mise punya alurnya sendiri. */
export const needsPlan = (target: string, source: string): boolean => target === "lib:all" || target.startsWith("newver:php:") || (source === "homebrew" && !target.includes(":"));

/** Jumlah paket yang berubah menurut rencana: diminta + pin yang ikut + dependent yang ikut diperbarui Homebrew. */
export const planTotal = (p: Plan): number => p.requested.length + p.pinned.length + p.dependents.length;

/** Pin yang dilewati brew (dependent ter-pin yang tidak ikut naik), dari catatan "pinned-skipped:a,b". */
export function pinnedSkipped(p: Plan): string[] {
  const n = p.notes.find((x) => x.startsWith("pinned-skipped:"));
  return n ? n.slice("pinned-skipped:".length).split(",").filter(Boolean) : [];
}

const listNote = (p: Plan, prefix: string): string[] => (p.notes.find((x) => x.startsWith(prefix))?.slice(prefix.length) ?? "").split(",").filter(Boolean);

/** Pustaka yang juga dipakai formula ter-pin dan harus terbukti cocok dulu, dari catatan "check-abi:a,b". */
export const abiChecked = (p: Plan): string[] => listNote(p, "check-abi:");

/** Yang harus terjadi sebelum tombol konfirmasi hidup. "agree" = perlu persetujuan tegas tanpa backup. */
export function planGate(p: Plan): "ok" | "agree" | "no" {
  if (p.notes.includes("current") || p.notes.includes("nothing") || p.notes.includes("dry-run-failed")) return "no";
  if (!p.backup || p.backup.ok) return "ok";
  return p.databases?.length ? "no" : "agree";
}
