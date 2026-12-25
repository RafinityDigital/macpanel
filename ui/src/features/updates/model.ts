export type Kind = "newver" | "runtime" | "service" | "app" | "tool" | "lib" | "panel";
/** Tab mengikuti istilah sidebar: "app" = halaman Aplikasi (layanan Homebrew + aplikasi npm digabung). */
export type TabKind = "newver" | "runtime" | "app" | "tool" | "lib" | "panel";
export type Tab = "all" | TabKind;

export interface U {
  kind: Kind;
  source: "homebrew" | "mise" | "npm" | "git";
  name: string;
  from: string;
  to: string;
  pinned: boolean;
  major: boolean;
  upgradable: boolean;
  /** Nilai yang dikirim ke /api/updates/apply (mis. "nginx", "mise:pnpm", "npm:9router"). */
  target: string;
  note: string;
  behind?: number;
  /** Paket terpasang yang memakai ini langsung ("dipakai oleh"). */
  used_by?: string[];
  /** Formula ter-pin yang me-link pustaka ini; with_pinned ikut diperbarui, blocked_by membuatnya dilewati. */
  pinned_dependents?: string[];
  with_pinned?: string[];
  blocked_by?: string[];
  /** Alasan pustaka dilewati dari "perbarui semua". */
  skip?: "major" | "pinned" | "blocked" | "needs";
  /** Upgrade ini ikut menaikkan pustaka yang ditahan pin (blocked_by), jadi tidak ditawarkan; needs = paket yang harus diperbarui dulu. */
  blocked_libs?: string[];
  needs?: string[];
  /** Penilaian pembaruan otomatis. */
  auto?: boolean;
  auto_reason?: string;
  auto_names?: string[];
  /** Tautan catatan rilis (http/https). */
  homepage?: string;
  /** Halaman panel untuk versi mayor runtime/database/layanan (id rute). */
  action_page?: "runtime" | "database" | "aplikasi";
}

/** Urutan tab setelah "Semua". Pustaka dan MacPanel di belakang karena paling jarang disentuh. */
export const TAB_KINDS: readonly TabKind[] = ["newver", "runtime", "app", "tool", "lib", "panel"];

export const tabOf = (u: U): TabKind => (u.kind === "service" ? "app" : u.kind);

export const upTarget = (u: U): string => u.target;

/** Versi mayor yang boleh di-upgrade dengan konfirmasi (allow_major): aplikasi npm (data dicadangkan, rollback) dan alat CLI Homebrew. */
export const majorApp = (u: U): boolean => u.major && u.upgradable && (u.source === "npm" || (u.source === "homebrew" && u.kind === "tool"));

/** Isi tab. "Semua" memuat semua kecuali pustaka; pustaka tampil sebagai SATU baris ringkasan (lihat libSummary). */
export function rowsFor(items: readonly U[], tab: Tab): U[] {
  if (tab !== "all") return items.filter((u) => tabOf(u) === tab);
  // Urut seperti tab (versi baru, runtime, aplikasi, alat, MacPanel) supaya yang paling berdampak tampil dulu.
  return items.filter((u) => u.kind !== "lib").sort((a, b) => TAB_KINDS.indexOf(tabOf(a)) - TAB_KINDS.indexOf(tabOf(b)));
}

/** Hitungan per tab. "Semua" = jumlah semua item (termasuk pustaka), jadi selalu sama dengan jumlah tab lain. */
export function tabCounts(items: readonly U[]): Record<Tab, number> {
  const c: Record<Tab, number> = { all: 0, newver: 0, runtime: 0, app: 0, tool: 0, lib: 0, panel: 0 };
  for (const u of items) {
    c[tabOf(u)] += 1;
    c.all += 1;
  }
  return c;
}

export interface LibPlan {
  /** Pustaka yang ikut "perbarui semua". */
  ok: U[];
  /** Pustaka yang dilewati beserta alasannya (mayor, di-pin, dipakai formula ter-pin tanpa versi pengganti). */
  skipped: U[];
  /** Formula ter-pin yang ikut diperbarui (pin dilepas sementara lalu dipasang lagi). */
  withPinned: string[];
}

/** Pembagian pustaka untuk tombol "Perbarui N pustaka". Sama dengan lab: skip dari server, ditambah mayor/pin sebagai sabuk pengaman. */
export function bulkLibs(items: readonly U[]): LibPlan {
  const libs = items.filter((u) => u.kind === "lib");
  const skipped = libs.filter((u) => !!u.skip || u.major || u.pinned);
  const ok = libs.filter((u) => !skipped.includes(u));
  const withPinned = [...new Set(ok.flatMap((u) => u.with_pinned ?? []))].sort();
  return { ok, skipped, withPinned };
}

/** Tujuan tautan #/pembaruan/<paket>: tab dan kueri yang menampilkan paket itu. Pustaka yang dilewati tidak ikut daftar yang bisa
 *  dicari (bagian Dilewati selalu tampil penuh), dan paket yang tidak punya pembaruan membuka daftar biasa. */
export function linkedUpdate(items: readonly U[], name: string): { tab: Tab; q: string } {
  const u = name ? items.find((x) => (x.source === "homebrew" || x.kind === "panel") && x.name === name) : undefined;
  if (!u) return { tab: "all", q: "" };
  if (u.kind === "panel") return { tab: "panel", q: "" };
  if (u.kind !== "lib") return { tab: "all", q: u.name };
  return { tab: "lib", q: bulkLibs(items).ok.includes(u) ? u.name : "" };
}

export type SkipReason = "major" | "pinned" | "blocked" | "needs";
/** Pustaka mayor yang juga dipakai formula ter-pin tanpa versi pengganti tampil sebagai "blocked" (alasan yang menahannya). */
export const skipReason = (u: U): SkipReason => (u.blocked_by?.length ? "blocked" : (u.skip ?? (u.major ? "major" : u.pinned ? "pinned" : "blocked")));

/** Pustaka yang dilewati SEMATA karena versi mayor (atau minor 0.x): boleh diperbarui sendiri dengan konfirmasi (allow_major).
 *  Pustaka di-pin atau yang dipakai formula ter-pin tanpa versi pengganti tetap tanpa tombol (lab juga menolaknya). */
export const majorLib = (u: U): boolean => u.kind === "lib" && u.source === "homebrew" && u.skip === "major" && !u.pinned && !u.blocked_by?.length;

/** Baris yang boleh di-pin/lepas pin: alat, layanan, dan runtime Homebrew (satu versi per formula). */
export const canPin = (u: U): boolean => u.source === "homebrew" && (u.kind === "tool" || u.kind === "service" || u.kind === "runtime");

/** Halaman asal baris (hash rute). Database Homebrew -> Database; layanan lain dan npm -> Aplikasi; alat/pustaka -> Sistem > Paket. */
export function originPage(u: U): string | null {
  switch (u.kind) {
    case "runtime":
    case "newver":
      return "runtime";
    case "service":
      return /^(postgresql|mysql|mariadb|redis|valkey)(@|$)/.test(u.name) ? "database" : "aplikasi";
    case "app":
      return "aplikasi";
    case "tool":
    case "lib":
      return "sistem/terpasang";
    default:
      return null;
  }
}

/** Versi mayor yang ditangani di halaman lain (runtime/database/layanan): tombol "Buka di halaman ..." menggantikan tombol mati. */
export const actionPage = (u: U): string | null => (u.major && !u.upgradable && u.action_page ? u.action_page : null);

/** Hanya http/https yang boleh menjadi tautan (server sudah menyaring; ini sabuk pengaman kedua). */
export const safeHref = (url?: string): string | null => (url && /^https?:\/\/[A-Za-z0-9.-]+(\/|$)/.test(url) ? url : null);
