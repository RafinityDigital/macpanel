/** Satu paket Homebrew terpasang (GET /api/updates/inventory = lab update inventory --json). */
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
  /** Kolom aksi (lab pkg): boleh dihapus, alasan terkunci, dipakai MacPanel, id katalog halaman Aplikasi. */
  removable?: boolean;
  block?: string;
  protected_reason?: string;
  app_id?: string;
}

/** Pratinjau POST /api/packages/remove/preview (= lab pkg remove <nama> --dry-run --json). */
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

/** Pratinjau POST /api/packages/autoremove/preview (= lab pkg autoremove --dry-run --json). */
export interface AutoremovePlan {
  items: { name: string; size_kb: number; protected_reason?: string }[];
  total_kb: number;
  blocked: string[];
  affected: string[];
  expect: string;
  ok: boolean;
}

/** Kata yang diketik untuk konfirmasi pembersihan pustaka (sama dengan updates.AutoremoveWord di Go). */
export const AUTOREMOVE_WORD = "autoremove";

export const PROTECT_REASONS = ["catalog", "database", "runtime", "core", "docker", "tunnel", "deploy", "tools", "ext", "bundle", "code", "git"] as const;
export const BLOCK_REASONS = ["missing", "protected", "runtime", "service", "lib", "pinned", "used", "auto", "running"] as const;

export type RowAction = { type: "remove" } | { type: "manage"; id: string } | { type: "lock"; key: string };

/** Aksi satu baris: Hapus (hanya alat dan aplikasi Mac yang layak), tautan Kelola di halaman Aplikasi (layanan di katalog),
 *  atau gembok dengan alasan (kunci i18n). Kode yang tidak dikenal tetap jadi gembok, tidak pernah tombol Hapus. */
export function rowAction(r: InvRow): RowAction {
  const p = r.protected_reason ?? "";
  const okKind = r.kind === "tool" || (r.kind === "app" && r.cask);
  if (r.removable && !p && !r.block && okKind) return { type: "remove" };
  if (r.app_id && r.kind === "app" && !r.cask) return { type: "manage", id: r.app_id };
  return { type: "lock", key: lockKey(p, r.block ?? "") };
}

/** Kunci i18n alasan terkunci: dipakai MacPanel (per alasan) lebih dulu, lalu alasan kelayakan. */
export function lockKey(protectedReason: string, block: string): string {
  if (protectedReason) return (PROTECT_REASONS as readonly string[]).includes(protectedReason) ? `system.inv.lock.p.${protectedReason}` : "system.inv.lock.p.code";
  if ((BLOCK_REASONS as readonly string[]).includes(block)) return `system.inv.lock.b.${block}`;
  return "system.inv.lock.b.protected";
}

/** Ukuran dari KB (du -sk) ke byte untuk fmtBytes. */
export const kbBytes = (kb: number | null | undefined): number => Math.max(0, kb ?? 0) * 1024;

export const INV_KINDS: readonly InvKind[] = ["app", "runtime", "tool", "lib"];

/** Teks yang dicari: nama, versi, deskripsi, dan siapa yang memakai paket ini. */
export const invText = (r: InvRow): string => `${r.name} ${r.version} ${r.desc} ${r.used_by.join(" ")}`;

/** Ringkasan hitungan untuk kalimat di atas tabel. */
export function invSummary(rows: readonly InvRow[]): { total: number; outdated: number; pinned: number; auto: number } {
  return {
    total: rows.length,
    outdated: rows.filter((r) => r.outdated).length,
    pinned: rows.filter((r) => r.pinned).length,
    auto: rows.filter((r) => !r.on_request).length,
  };
}

/** Teks "dipakai oleh" yang ringkas: tiga nama pertama + sisanya sebagai angka. */
export function usedByText(r: InvRow, max = 3): { names: string[]; more: number } {
  const names = r.used_by.slice(0, max);
  return { names, more: Math.max(0, Math.max(r.used_by_count, r.used_by.length) - names.length) };
}
