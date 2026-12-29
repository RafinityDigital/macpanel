/** Plan from GET /api/updates/plan (macpanel update plan --json). */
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
  /** Databases that are touched: without a backup the update is refused. */
  databases?: string[];
  /** Whether a backup can be made now; loc = name of the backup disk. */
  backup?: { ok: boolean; loc: string; last: number };
}

/** A plan is only relevant for Homebrew packages (a single formula, all libraries, a new PHP series); npm and mise have their own flow. */
export const needsPlan = (target: string, source: string): boolean => target === "lib:all" || target.startsWith("newver:php:") || (source === "homebrew" && !target.includes(":"));

/** Number of packages that change according to the plan: requested + pinned ones that come along + dependents that Homebrew updates along. */
export const planTotal = (p: Plan): number => p.requested.length + p.pinned.length + p.dependents.length;

/** Pinned ones skipped by brew (pinned dependents that are not raised along), from the note "pinned-skipped:a,b". */
export function pinnedSkipped(p: Plan): string[] {
  const n = p.notes.find((x) => x.startsWith("pinned-skipped:"));
  return n ? n.slice("pinned-skipped:".length).split(",").filter(Boolean) : [];
}

const listNote = (p: Plan, prefix: string): string[] => (p.notes.find((x) => x.startsWith(prefix))?.slice(prefix.length) ?? "").split(",").filter(Boolean);

/** Libraries that a pinned formula also uses and that must first be proven to match, from the note "check-abi:a,b". */
export const abiChecked = (p: Plan): string[] => listNote(p, "check-abi:");

/** What must happen before the confirm button is enabled. "agree" = needs explicit consent without a backup. */
export function planGate(p: Plan): "ok" | "agree" | "no" {
  if (p.notes.includes("current") || p.notes.includes("nothing") || p.notes.includes("dry-run-failed")) return "no";
  if (!p.backup || p.backup.ok) return "ok";
  return p.databases?.length ? "no" : "agree";
}
