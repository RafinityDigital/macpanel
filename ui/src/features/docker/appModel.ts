import { decimalSep } from "../../i18n";
import { appDesc } from "../../serverText";
export type AppState = "not_installed" | "stopped" | "running" | "removed";

export type Category = "monitoring" | "database" | "developer" | "productivity" | "network" | "storage" | "media" | "other";

export const CATEGORIES: readonly Category[] = ["monitoring", "database", "developer", "productivity", "network", "storage", "media", "other"];

export interface AppInfo {
  id: string;
  name: string;
  desc: string;
  state: AppState;
  ref: string;
  site: string;
  containers: number;
  running: number;
  data_kept: boolean;
  kind: "git" | "image";
  category: Category;
  ram_mb: number;
  verified: boolean;
  source: string;
  notes: string;
  open_path?: string;
}

export interface AppRef {
  ref: string;
  kind: "tag" | "branch";
}

export interface AppVersions {
  refs: AppRef[];
  current: string;
}

export type Tone = "ok" | "warn" | "mute";

export const stateTone = (s: AppState): Tone => (s === "running" ? "ok" : s === "stopped" ? "warn" : "mute");

/** Versi bawaan: rilis (tag) terbaru; cabang hanya bila tidak ada tag. null bila daftar kosong. */
export function defaultRef(refs: AppRef[]): string | null {
  return refs.find((r) => r.kind === "tag")?.ref ?? refs[0]?.ref ?? null;
}

/** Pasang butuh Docker berjalan, dan aplikasi belum terpasang (atau sudah dihapus dengan data disimpan). */
export function installable(a: AppInfo, dockerRunning: boolean): boolean {
  return dockerRunning && (a.state === "not_installed" || a.state === "removed");
}

/** Hapus pada aplikasi yang masih punya container butuh Docker; yang sudah dihapus (data disimpan) tinggal membersihkan sisa. */
export function removable(a: AppInfo, dockerRunning: boolean): boolean {
  if (a.state === "removed") return true;
  return (a.state === "running" || a.state === "stopped") && dockerRunning;
}

/** Menghapus data tidak bisa dibatalkan: wajib mengetik ulang id aplikasi. Tanpa data, tidak perlu mengetik. */
export function removeReady(deleteData: boolean, typed: string, id: string): boolean {
  return !deleteData || typed === id;
}

export const siteUrl = (site: string): string | null => (/^[a-z0-9][a-z0-9.-]{0,60}$/.test(site) ? `https://${site}` : null);

/** Alamat tombol Buka: situs + jalur masuk dari manifest (mis. konsol yang bukan di akar). Jalur tak sah diabaikan, tidak pernah dipakai mentah. */
export function openUrl(a: Pick<AppInfo, "site" | "open_path">): string | null {
  const base = siteUrl(a.site);
  if (!base) return null;
  const p = a.open_path ?? "";
  return /^(\/[A-Za-z0-9._~/-]{0,100})?$/.test(p) && !p.includes("..") && !p.includes("//") ? base + p : base;
}

export const isInstalled = (a: AppInfo): boolean => a.state === "running" || a.state === "stopped";

/** Teks yang dicari kolom cari: nama, id, deskripsi, dan kategori (supaya mengetik "database" menemukan semua aplikasi database). */
/** Teks pencarian: deskripsi dalam bahasa UI dan teks asli, supaya kata kunci dari kedua bahasa ketemu. */
export const appSearchText = (a: AppInfo): string => `${a.name} ${a.id} ${appDesc(a)} ${a.desc} ${a.category}`;

/** Estimasi memori dari manifest: "~150 MB", "~1.2 GB", atau "" bila tidak diketahui. Hanya perkiraan, bukan ukuran nyata. */
export function ramLabel(mb: number): string {
  if (!Number.isFinite(mb) || mb <= 0) return "";
  return mb >= 1024 ? `~${(mb / 1024).toFixed(1).replace(".", decimalSep())} GB` : `~${Math.round(mb)} MB`;
}

/** Jumlah estimasi memori aplikasi yang sedang berjalan. */
export function runningRam(apps: readonly AppInfo[]): number {
  return apps.filter((a) => a.state === "running").reduce((n, a) => n + Math.max(0, a.ram_mb || 0), 0);
}

/** Aplikasi dari sumber luar (belum diverifikasi) wajib ditinjau dan disetujui eksplisit sebelum dipasang. */
export const needsReview = (a: AppInfo): boolean => !a.verified;

export function canConfirmInstall(a: AppInfo, accepted: boolean, picked: string | null): boolean {
  return !!picked && (!needsReview(a) || accepted);
}

export interface AppInspect {
  id: string;
  name: string;
  verified: boolean;
  source: string;
  env_names: string[];
  services: { name: string; image: string; ports: string[]; volumes: string[] }[];
  policy_errors?: string[];
}

export interface CatalogSource {
  id: string;
  url: string;
  synced: number;
  apps: string[];
  rejected: { file: string; why: string }[];
}

/** Cermin pola Go/Python: hanya https, tanpa kredensial, bukan IP mentah atau localhost. */
const SRC_URL = /^https:\/\/[A-Za-z0-9][A-Za-z0-9.-]{0,100}\.[a-z]{2,}(:[0-9]{1,5})?\/[A-Za-z0-9._~/-]{1,200}$/;
export function validSourceUrl(u: string): boolean {
  if (!SRC_URL.test(u) || u.includes("@") || u.includes("..")) return false;
  const host = u.split("/")[2].split(":")[0];
  return !/^[0-9.]+$/.test(host) && host !== "localhost";
}
