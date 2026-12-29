/** Satu paket Homebrew terpasang (GET /api/updates/inventory = macpanel update inventory --json). */
export type InvKind = "app" | "runtime" | "tool" | "lib";

export interface InvRow {
  name: string;
  version: string;
  kind: InvKind;
  service: boolean;
  cask: boolean;
  pinned: boolean;
  on_request: boolean;
  used_by: string[];
  used_by_count: number;
  outdated: boolean;
  latest: string;
  desc: string;
  homepage?: string;
  /** Action column (macpanel pkg): may be removed, reason for the lock, used by MacPanel, catalog id of the Apps page. */
  removable?: boolean;
  block?: string;
  protected_reason?: string;
  app_id?: string;
}

/** Preview from POST /api/packages/remove/preview (= macpanel pkg remove <name> --dry-run --json). */
export interface RemovePlan {
  name: string;
  cask: boolean;
  kind: string;
  version: string;
  eligible: boolean;
  block: string;
  protected_reason: string;
  used_by: string[];
  size_kb: number;
  orphans: { name: string; size_kb: number }[];
  brewfile: string[];
  keeps_data: boolean;
  command: string;
  other_kind: boolean;
}

/** Pratinjau POST /api/packages/autoremove/preview (= macpanel pkg autoremove --dry-run --json). */
export interface AutoremovePlan {
  items: { name: string; size_kb: number; protected_reason?: string }[];
  total_kb: number;
  blocked: string[];
  affected: string[];
  expect: string;
  ok: boolean;
}

/** The word typed to confirm the library cleanup (same as updates.AutoremoveWord in Go). */
export const AUTOREMOVE_WORD = "autoremove";

export const PROTECT_REASONS = ["catalog", "database", "runtime", "core", "docker", "tunnel", "deploy", "tools", "ext", "bundle", "code", "git"] as const;
export const BLOCK_REASONS = ["missing", "protected", "runtime", "service", "lib", "pinned", "used", "auto", "running"] as const;

export type RowAction = { type: "remove" } | { type: "manage"; id: string } | { type: "lock"; key: string };

/** Action of one row: Remove (only eligible tools and Mac apps), the Manage in Apps link (services in the catalog), or a padlock with a reason (i18n key). An
 *  unknown code still becomes a padlock, never a Remove button. */
export function rowAction(r: InvRow): RowAction {
  const p = r.protected_reason ?? "";
  const okKind = r.kind === "tool" || (r.kind === "app" && r.cask);
  if (r.removable && !p && !r.block && okKind) return { type: "remove" };
  if (r.app_id && r.kind === "app" && !r.cask) return { type: "manage", id: r.app_id };
  return { type: "lock", key: lockKey(p, r.block ?? "") };
}

/** i18n key of the lock reason: used by MacPanel (per reason) first, then the eligibility reason. */
export function lockKey(protectedReason: string, block: string): string {
  if (protectedReason) return (PROTECT_REASONS as readonly string[]).includes(protectedReason) ? `system.inv.lock.p.${protectedReason}` : "system.inv.lock.p.code";
  if ((BLOCK_REASONS as readonly string[]).includes(block)) return `system.inv.lock.b.${block}`;
  return "system.inv.lock.b.protected";
}

/** Size from KB (du -sk) to bytes for fmtBytes. */
export const kbBytes = (kb: number | null | undefined): number => Math.max(0, kb ?? 0) * 1024;

export const INV_KINDS: readonly InvKind[] = ["app", "runtime", "tool", "lib"];

/** The text that is searched: name, version, description and what uses this package. */
export const invText = (r: InvRow): string => `${r.name} ${r.version} ${r.desc} ${r.used_by.join(" ")}`;

/** The filter that is active when the tab opens: directly installed packages, not the hundreds of libraries that came along. */
export const INV_DEFAULT = "direct";

/** Filters of the Packages tab, in order of how often they are needed. "Can be removed" uses the same rule as the Remove button. */
export const INV_FACETS: readonly { id: string; key: string; test: (r: InvRow) => boolean }[] = [
  { id: INV_DEFAULT, key: "system.inv.f.direct", test: (r) => r.on_request },
  { id: "outdated", key: "system.inv.f.outdated", test: (r) => r.outdated },
  { id: "removable", key: "system.inv.f.removable", test: (r) => rowAction(r).type === "remove" },
  { id: "pinned", key: "system.inv.held", test: (r) => r.pinned },
  ...INV_KINDS.map((k) => ({ id: k, key: `system.inv.k.${k}`, test: (r: InvRow) => r.kind === k })),
];

/** i18n key for the kind of one package (singular). "app" is always a cask or a service. */
export const kindKey = (r: InvRow): string => `system.inv.one.${r.cask ? "cask" : r.service ? "service" : r.kind}`;

/** Link to the same row on another page; a package name can contain "/" (tap) and "@". */
export const updateHash = (r: InvRow): string => `#/pembaruan/${encodeURIComponent(r.name)}`;
export const appHash = (id: string): string => `#/aplikasi/${encodeURIComponent(id)}`;

/** Summary of the counts for the sentence above the table. */
export function invSummary(rows: readonly InvRow[]): { direct: number; auto: number } {
  const direct = rows.filter((r) => r.on_request).length;
  return { direct, auto: rows.length - direct };
}

/** Short "used by" text: the first few names + the rest as a number (the server sends at most 20 names). */
export function usedByText(r: InvRow, max = 3): { names: string[]; more: number } {
  const names = r.used_by.slice(0, max);
  return { names, more: Math.max(0, Math.max(r.used_by_count, r.used_by.length) - names.length) };
}
