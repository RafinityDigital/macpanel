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
}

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
