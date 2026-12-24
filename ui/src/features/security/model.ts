import { t } from "../../i18n";
import type { Tone } from "../../ui";

// Logika murni halaman Keamanan (tanpa React) supaya bisa diuji langsung.

export interface SessionRow {
  id: number;
  browser: string;
  os: string;
  ip: string;
  device: string;
  created: number;
  last_seen: number;
  expires: number;
  current: boolean;
}

export type LoginResult = "ok" | "ok_no2fa" | "trusted" | "fail_password" | "fail_totp" | "locked" | "logout";

export interface LoginRow {
  id: number;
  at: number;
  user: string;
  result: LoginResult | "";
  browser: string;
  os: string;
  ip: string;
  device: string;
}

export interface NewLoginRow {
  id: number;
  at: number;
  user: string;
  ip: string;
  device: string;
  browser: string;
  os: string;
}

export interface TailDevice {
  name: string;
  dns: string;
  os: string;
  ips: string[];
  online: boolean;
  self: boolean;
  allowed: boolean;
  partial: boolean;
  client: boolean;
}

export interface PanelAccess {
  mode: "devices" | "tailnet" | "unknown";
  host: string;
  sha: string;
  exists: boolean;
  custom: number;
  devices: TailDevice[];
  others: { ip: string; comment: string }[];
  client_ip: string;
  client_device: string;
  client_local: boolean;
  tailnet_error: string | null;
  backups: number;
}

/** Lama tanpa sentuhan sebagai kata: 15 menit, 1 jam. */
export const idleSpan = (minutes: number): string => (minutes % 60 === 0 ? t("idle.hours", { n: minutes / 60 }) : t("idle.minutes", { n: Math.round(minutes) }));

/** "Chrome di macOS"; bagian yang tidak dikenali tidak ditebak. Keduanya kosong: "-". */
export function uaText(browser: string, os: string): string {
  if (browser && os) return t("sec.ua.both", { browser, os });
  return browser || os || "-";
}

/** Label perangkat tepercaya dibuat server dalam bahasa Indonesia ("Chrome di macOS", internal/auth/devices.go DeviceLabel). */
export function deviceLabel(raw: string): string {
  const m = /^(.+) di (.+)$/.exec(raw);
  if (!m) return raw;
  return uaText(m[1], m[2] === "perangkat tidak dikenal" ? t("sec.ua.unknown") : m[2]);
}

/** Filter riwayat login (id dikirim ke server sebagai ?result=). */
export const LOGIN_FILTERS = ["all", "ok", "fail", "locked", "logout"] as const;
export type LoginFilter = (typeof LOGIN_FILTERS)[number];

export function resultLabel(r: LoginRow["result"]): string {
  switch (r) {
    case "ok":
      return t("sec.res.ok");
    case "ok_no2fa":
      return t("sec.res.okNo2fa");
    case "trusted":
      return t("sec.res.trusted");
    case "fail_password":
      return t("sec.res.failPw");
    case "fail_totp":
      return t("sec.res.failTotp");
    case "locked":
      return t("sec.res.locked");
    case "logout":
      return t("sec.res.logout");
  }
  return "-";
}

export function resultTone(r: LoginRow["result"]): Tone {
  if (r === "ok" || r === "trusted" || r === "ok_no2fa") return "ok";
  if (r === "fail_password" || r === "fail_totp") return "warn";
  if (r === "locked") return "bad";
  return "mute";
}

/** Alamat yang dikirim saat menyimpan daftar: semua IP perangkat yang dicentang (bukan Mac mini ini; itu selalu diizinkan server) + alamat lain yang dipertahankan. */
export function selectedIPs(devices: readonly TailDevice[], picked: ReadonlySet<string>, keepOthers: readonly string[]): string[] {
  const out: string[] = [];
  for (const d of devices) if (!d.self && picked.has(d.name)) out.push(...d.ips);
  for (const ip of keepOthers) if (!out.includes(ip)) out.push(ip);
  return out;
}

/** Pilihan awal: perangkat yang seluruh IP-nya sudah diizinkan. */
export function initialPick(devices: readonly TailDevice[]): Set<string> {
  return new Set(devices.filter((d) => !d.self && d.allowed).map((d) => d.name));
}

/** Alasan tombol Simpan dinonaktifkan; "" bila boleh disimpan. Server memeriksa ulang hal yang sama. */
export function applyBlock(pa: PanelAccess, picked: ReadonlySet<string>, keepOthers: readonly string[]): string {
  const ips = selectedIPs(pa.devices, picked, keepOthers);
  if (ips.length === 0) return t("sec.pa.needOne");
  if (!pa.client_local && !pa.devices.some((d) => d.self && d.ips.includes(pa.client_ip))) {
    const mine = pa.devices.find((d) => d.client);
    if (mine && !mine.self && !picked.has(mine.name)) return t("sec.pa.needSelf", { name: mine.name });
    if (!mine && !keepOthers.includes(pa.client_ip)) return t("sec.pa.unknownClient", { ip: pa.client_ip });
  }
  return "";
}

/** Apakah pilihan berbeda dari keadaan tersimpan (tombol Simpan hanya aktif bila ada perubahan, kecuali saat mengaktifkan). */
export function changed(pa: PanelAccess, picked: ReadonlySet<string>, keepOthers: readonly string[]): boolean {
  const before = initialPick(pa.devices);
  if (before.size !== picked.size || [...picked].some((n) => !before.has(n))) return true;
  if (pa.devices.some((d) => !d.self && d.partial)) return true;
  return keepOthers.length !== pa.others.length;
}
