// Model paparan layanan: tipe, label status, dan pengurutan. Keputusan "perlu perhatian" dibuat server (status);
// keadaan blokirnya dibaca dari aturan firewall yang sedang berlaku.
import type { Tone } from "../../ui";
import { t } from "../../i18n";
import { blockState, helperReady, protectedReason, type FwStatus } from "../firewall/model";

export type Scope = "loopback" | "tailnet" | "all" | "lan";
export type Status = "loopback" | "tailnet" | "system" | "guarded" | "blocked" | "unknown" | "allowed" | "flagged";

export interface ExItem {
  key: string;
  proc: string;
  pid: number | null;
  port: number;
  bind: string;
  scope: Scope;
  system: boolean;
  lan_reachable: boolean | null;
  pf_guarded?: boolean;
  service: string;
  hidden: boolean;
  status: Status;
}

export interface ExView {
  now: { at: number; lan_ip: string | null; errors: string[] } | null;
  stale: boolean;
  items: ExItem[];
  allowed: string[];
  defaults: string[];
  findings: number;
  confirm_samples: number;
  interval: number;
  can_edit: boolean;
}

/** Status di tabel: status server ditambah dua keadaan aturan blokir yang hanya diketahui dari firewall. */
export type RowStatus = Status | "off" | "unproven";

const TONES: Record<RowStatus, Tone> = { flagged: "bad", off: "bad", unproven: "warn", unknown: "warn", allowed: "ok", guarded: "ok", blocked: "ok", system: "mute", tailnet: "ok", loopback: "ok" };
const ORDER: Record<RowStatus, number> = { off: 0, flagged: 0, unproven: 1, unknown: 1, allowed: 2, guarded: 3, blocked: 4, system: 5, tailnet: 6, loopback: 7 };

/** Teks status yang menyebut artinya, tidak hanya warna. */
export const statusInfo = (s: RowStatus): { label: string; tone: Tone; hint: string } => ({ label: t(`system.ex.st.${s}`), tone: TONES[s], hint: t(`system.ex.st.${s}.hint`) });

/**
 * Status satu layanan. Pemeriksaan server berjalan tiap 5 menit dan hanya tahu aturan TERTULIS, jadi blokir dinilai dari `fw`:
 * aturan yang baru dipasang atau dihapus langsung terlihat, dan aturan yang tidak berlaku tidak disebut "Diblokir".
 */
export function rowStatus(i: ExItem, allowed: readonly string[], fw: FwStatus | null): RowStatus {
  if (i.status === "loopback" || i.status === "tailnet") return i.status;
  const b = blockState(i.port, i.pf_guarded === true || i.status === "guarded", fw);
  if (b === "blocked") return "guarded";
  if (b !== "none") return b;
  if (i.status !== "guarded") return i.status;
  // Aturannya sudah tidak ada sejak pemeriksaan terakhir: nilai lagi seperti server menilai layanan tanpa aturan.
  if (i.system) return "system";
  if (i.lan_reachable === null) return "unknown";
  if (!i.lan_reachable) return "blocked";
  return allowed.includes(i.key) ? "allowed" : "flagged";
}

export interface ExRow {
  item: ExItem;
  status: RowStatus;
  /** Alamat yang didengarkan; IPv4 dan IPv6 dari layanan yang sama jadi satu baris. */
  binds: string[];
}

/** Baris tabel: satu per layanan dan port, yang perlu perhatian dulu, tanpa yang hanya bisa dibuka dari Mac ini. */
export function exRows(v: Pick<ExView, "items" | "allowed">, fw: FwStatus | null): ExRow[] {
  const by = new Map<string, ExRow>();
  for (const item of v.items) {
    const status = rowStatus(item, v.allowed, fw);
    if (status === "loopback") continue;
    const old = by.get(item.key);
    if (!old) {
      by.set(item.key, { item, status, binds: [item.bind] });
      continue;
    }
    if (!old.binds.includes(item.bind)) old.binds.push(item.bind);
    if (ORDER[status] < ORDER[old.status]) {
      old.item = item;
      old.status = status;
    }
  }
  return [...by.values()].sort((a, b) => ORDER[a.status] - ORDER[b.status] || a.item.port - b.item.port || a.item.proc.localeCompare(b.item.proc));
}

/** Layanan yang hanya bisa dibuka dari Mac ini, "nama port"; IPv4 dan IPv6 digabung. */
export const localServices = (items: readonly ExItem[]): string[] => [...new Set(items.filter((i) => i.status === "loopback").sort((a, b) => a.port - b.port).map((i) => `${i.proc} ${i.port}`))];

/** Nama yang dibaca manusia: proses, atau layanan yang dikenali dari nomor port bila prosesnya milik sistem. */
export function displayName(i: Pick<ExItem, "proc" | "hidden" | "service" | "port">): string {
  if (!i.hidden) return i.proc;
  if (i.port === 22) return "SSH";
  if (i.port === 5900) return t("system.ex.screen");
  return i.service ? t("system.ex.hiddenSvc", { service: i.service }) : t("system.ex.hidden");
}

/** Kalimat ringkasan di atas tabel. `bad`: ada yang perlu dilihat, atau hasilnya tidak bisa dipegang. */
export function summary(v: Pick<ExView, "now" | "stale">, rows: readonly ExRow[]): { text: string; bad: boolean } {
  if (!v.now) return { text: t("system.ex.sum.none"), bad: false };
  const count = (s: RowStatus) => rows.filter((r) => r.status === s).length;
  const flagged = count("flagged") > 0 ? t("system.ex.sum.flagged", { n: count("flagged") }) : "";
  if (count("off") > 0) return { text: [t("system.ex.sum.off", { n: count("off") }), flagged].filter(Boolean).join(" "), bad: true };
  if (v.stale) return { text: t("system.ex.sum.stale"), bad: true };
  if (flagged) return { text: flagged, bad: true };
  if (v.now.lan_ip === null) return { text: t("system.ex.sum.noip"), bad: true };
  return { text: t("system.ex.sum.ok"), bad: false };
}

export const isDefaultEntry = (e: string, defaults: readonly string[]): boolean => defaults.includes(e);

/** Entri "proses:port" di daftar yang ditandai wajar, ditulis dengan nama yang sama seperti di tabel ("?" = proses milik sistem). */
export function entryName(entry: string): string {
  const i = entry.lastIndexOf(":");
  const proc = entry.slice(0, i);
  const port = Number(entry.slice(i + 1));
  return t("system.ex.srPort", { name: displayName({ proc, hidden: proc === "?", service: "", port }), port });
}

/**
 * SSH sedang menyala? Pemeriksaan selalu mencoba port 22 di alamat jaringan rumah, dan port itu tidak bisa diblokir dari panel,
 * jadi tidak ada di daftar berarti Login Jarak Jauh mati. Null = belum diperiksa, sudah lama, atau alamatnya tidak terbaca.
 */
export function sshOn(v: Pick<ExView, "now" | "stale" | "items"> | null): boolean | null {
  if (!v?.now || v.stale || v.now.lan_ip === null) return null;
  return v.items.some((i) => i.port === 22);
}

/** Baris yang punya tombol Blokir: mungkin terjangkau dan portnya tidak dilindungi. Tombolnya tetap ada (mati) selama firewall belum siap. */
export function blockable(r: ExRow, fw: FwStatus | null): boolean {
  if (!fw) return false;
  return ["flagged", "allowed", "unknown", "system"].includes(r.status) && protectedReason(r.item.port, "tailnet", fw) === "";
}

/** Sebab tombol Blokir mati, atau "" bila siap dipakai. */
export function blockOff(fw: FwStatus | null): "" | "helper" | "pf" {
  if (!fw || !helperReady(fw)) return "helper";
  return fw.helper.pf_enabled === false ? "pf" : "";
}

/** Bisa diblokir sekarang juga dari barisnya. */
export const canBlock = (r: ExRow, fw: FwStatus | null): boolean => blockOff(fw) === "" && blockable(r, fw);
