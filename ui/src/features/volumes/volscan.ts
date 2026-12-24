import type { Volume } from "./model";

/** Pilihan disk di tab Ruang disk: semua, disk internal, atau satu disk eksternal (titik pasangnya). */
export type DiskSel = "all" | "internal" | string;

export interface VolDir {
  name: string;
  bytes: number;
}
export interface VolLarge {
  path: string;
  bytes: number;
  age_days: number;
}
export interface VolScan {
  at: number;
  mount: string;
  name: string;
  dirs: VolDir[];
  large: VolLarge[];
  large_total: number;
  complete: boolean;
  unreadable: string[];
  truncated: boolean;
}

/** Hanya disk yang bisa dipilih: internal dan eksternal yang terpasang. Jaringan dan image tidak ditelusuri. */
export const pickable = (vols: Volume[]) =>
  vols.filter((v) => v.kind === "internal" || v.kind === "external");

/** Pilihan yang disimpan bisa basi (disk dicabut): kembali ke "all" bila disknya tidak ada lagi. */
export function validSel(sel: DiskSel, vols: Volume[]): DiskSel {
  if (sel === "all" || sel === "internal") return sel;
  return vols.some((v) => v.kind === "external" && v.mount === sel)
    ? sel
    : "all";
}

/** Disk mana yang tampil untuk pilihan ini. */
export function volsFor(sel: DiskSel, vols: Volume[]): Volume[] {
  const p = pickable(vols);
  if (sel === "all") return p;
  if (sel === "internal") return p.filter((v) => v.kind === "internal");
  return p.filter((v) => v.mount === sel);
}

/** Nama disk yang isinya pernah dianalisis tetapi sekarang tidak terpasang: disebut, supaya tidak hilang diam-diam. */
export function missingScans(scans: Record<string, VolScan>, vols: readonly Volume[]): string[] {
  return Object.values(scans).filter((s) => !vols.some((v) => v.mount === s.mount)).map((s) => s.name);
}

/** Bagian internal (pemakaian folder rumah, pembersihan, memori) tampil di "all" dan "internal". */
export const showInternal = (sel: DiskSel) =>
  sel === "all" || sel === "internal";

/** Nama baris berkas yang tidak berada di folder mana pun (cli/labcli/volscan.py ROOT_FILES). */
export const ROOT_FILES = "(file di akar)";

/** Hasil tersimpan dari server, divalidasi: entri yang bentuknya salah dibuang, bukan ditebak. */
export function parseScans(v: unknown): Record<string, VolScan> {
  const s = (v as { scans?: unknown } | null)?.scans;
  if (!s || typeof s !== "object") return {};
  const out: Record<string, VolScan> = {};
  for (const [k, d] of Object.entries(s as Record<string, VolScan>)) {
    const ok =
      d &&
      typeof d.mount === "string" &&
      d.mount === k &&
      Number.isFinite(d.at) &&
      Array.isArray(d.dirs) &&
      Array.isArray(d.large) &&
      d.dirs.every(
        (r) => r && typeof r.name === "string" && Number.isFinite(r.bytes),
      ) &&
      d.large.every(
        (r) =>
          r &&
          typeof r.path === "string" &&
          Number.isFinite(r.bytes) &&
          Number.isFinite(r.age_days),
      );
    if (ok)
      out[k] = {
        ...d,
        unreadable: Array.isArray(d.unreadable) ? d.unreadable : [],
        complete: d.complete === true,
        truncated: d.truncated === true,
      };
  }
  return out;
}

/** Jalur lengkap untuk disalin: titik pasang + jalur relatif. */
export const fullPath = (mount: string, rel: string) =>
  `${mount.replace(/\/+$/, "")}/${rel.replace(/^\/+/, "")}`;
