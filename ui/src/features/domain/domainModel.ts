// Cermin cli/labcli/domain.py (validasi akhiran). Dijaga tes agar daftar dan aturannya tidak menyimpang dari server.
export const RECOMMENDED = ["lab", "test", "internal", "home.arpa"] as const;
export const RESERVED = ["local", "localhost", "onion", "invalid", "example", "arpa", "in-addr.arpa", "ip6.arpa", "alt"];
export const PUBLIC = (
  "com net org io ai co me tv cc xyz info biz online site tech cloud store shop blog one app dev page new zip mov foo day " +
  "app edu gov mil int cn ru de uk fr jp in us nl br au ca id my sg th vn ph kr tw hk es it pl se no fi dk ch at be pt gr " +
  "tr ua cz ro hu bg ir il za mx ar cl pe ve nz ie"
).split(" ");
export const COLLISION = ["home", "corp", "lan", "intranet", "private", "localdomain", "internal-lab"];

export type Level = "ok" | "warn" | "bad";
export interface Check { tld: string; ok: boolean; level: Level; code: string }

const LABEL = "[a-z]([a-z0-9-]{0,18}[a-z0-9])?";
const TLD_RE = new RegExp(`^${LABEL}(\\.${LABEL}){0,2}$`);

export function validateTld(raw: string | null | undefined): Check {
  const t = (raw ?? "").trim().toLowerCase().replace(/^\.+/, "");
  if (!t) return { tld: "", ok: false, level: "bad", code: "empty" };
  if (t.length > 40 || !TLD_RE.test(t)) return { tld: t, ok: false, level: "bad", code: "format" };
  if ((RECOMMENDED as readonly string[]).includes(t)) return { tld: t, ok: true, level: "ok", code: "recommended" };
  const last = t.split(".").pop() ?? t;
  if (RESERVED.includes(t) || RESERVED.includes(last)) return { tld: t, ok: false, level: "bad", code: "reserved" };
  if (PUBLIC.includes(last) || (!t.includes(".") && t.length === 2)) return { tld: t, ok: false, level: "bad", code: "public" };
  if (COLLISION.includes(last)) return { tld: t, ok: true, level: "warn", code: "collision" };
  return { tld: t, ok: true, level: "warn", code: "custom" };
}

export interface DomainSite { name: string; kind: string; hosts: string[]; wildcard: boolean; cert: boolean; cert_ours: boolean; system: boolean }
export interface DomainStatus {
  tld: string;
  old: string | null;
  sites: DomainSite[];
  other_confs: string[];
  compose_apps: string[];
  env_hits: { site: string; file: string; key: string }[];
  job_hits: string[];
  dns: { conf: boolean; ip: string | null; tlds: string[]; resolver: { exists: boolean; managed_by_tailscale: boolean } };
  panel_origins: string[];
  recommended: string[];
  check?: Check;
  plan?: { old: string; new: string; sites: { name: string; to: string[] }[] };
  plan_error?: string;
}

export type Manual = { code: "tailscale_dns" | "env_urls" | "restart_apps" | "jobs_urls" | "relogin"; tld?: string; ip?: string; n?: number; apps?: string[]; jobs?: string[]; host?: string };
export interface SetResult { old: string; new: string; backup: string; manual: Manual[]; warn_certs: string[]; panel_restart: boolean }

/** Keluaran `lab domain set|finish|rollback` berakhir dengan satu baris `OK: {json}`; ambil JSON-nya. */
function okLine<T>(out: string): T | null {
  for (const ln of out.split("\n").reverse()) {
    const i = ln.indexOf("OK: {");
    if (i >= 0) {
      try {
        return JSON.parse(ln.slice(i + 4)) as T;
      } catch {
        return null;
      }
    }
  }
  return null;
}

export const parseResult = (out: string) => okLine<SetResult>(out);

/** Situs dan aplikasi yang dibuat atau diubah sesudah penggantian: rollback mempertahankannya, hanya nama hostnya yang kembali. */
export const keptNames = (out: string): string[] => okLine<{ kept?: string[] }>(out)?.kept ?? [];

/** Alamat panel yang berhenti bekerja sesudah aksi ini, bila halaman ini sedang dibuka lewat alamat itu; dan alamat penggantinya. */
export function leavingHost(host: string, act: "finish" | "rollback", d: Pick<DomainStatus, "tld" | "old">): { host: string; next: string } | null {
  if (!d.old) return null;
  const [gone, stays] = act === "finish" ? [d.old, d.tld] : [d.tld, d.old];
  return host.endsWith(`.${gone}`) ? { host, next: `panel.${stays}` } : null;
}

export type DomainPhase = "normal" | "transition";
export const phaseOf = (d: Pick<DomainStatus, "old">): DomainPhase => (d.old ? "transition" : "normal");

/** Tombol Lanjut aktif bila akhiran sah, berbeda dari sekarang, dan (untuk yang tidak disarankan) risikonya sudah disetujui. */
export function canReview(c: Check, current: string, acceptedRisk: boolean): boolean {
  return c.ok && c.tld !== current && (c.level !== "warn" || acceptedRisk);
}

export const confirmMatches = (typed: string, tld: string) => typed.trim() !== "" && typed === tld;

/** Sasaran DNS Tailscale (split DNS): domain dan nameserver yang harus diisi di konsol admin. */
export function tailscaleTarget(tld: string, ip: string | null) {
  return { domain: tld, nameserver: ip ?? "" };
}
