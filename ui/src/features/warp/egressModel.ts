// Model murni (tanpa React) untuk koneksi di kartu Koneksi. Diuji di egressModel.test.ts.

export type SourceKind = "warp" | "tor" | "ssh" | "custom" | "proxy";

export interface EgressSource {
  id: string;
  kind: SourceKind;
  port: number;
  alive: boolean;
  running: boolean;
  installed?: boolean;
  progress?: number;
  host?: string;
  ssh_port?: number;
  user?: string;
  key?: string;
  scheme?: string;
  up_port?: number;
  login?: boolean;
  /** Dibuat lewat panduan VPS: kunci khusus dan perintah pembatalan dikenal panel. */
  managed?: boolean;
  /** Kode alasan tunnel VPS belum tersambung (err.vps.why_<kode>), "" bila tidak ada. */
  why?: string;
  since?: number | null;
  last_down?: number | null;
  /** true: tidak ada yang mengamati saat putus, jadi last_down hanya batas akhirnya. */
  down_approx?: boolean;
  check?: EgressCheck | null;
  /** Hanya jenis proxy (akun atau langganan lewat mihomo). */
  mode?: "links" | "sub";
  count?: number;
  types?: Record<string, number>;
  /** Akun yang tidak dipakai: kode alasan (err.px.skip_<kode>) -> jumlah. */
  skipped?: Record<string, number>;
  updated?: number;
  usage?: { used?: number; total?: number; expire?: number };
  /** "auto" atau kunci server. */
  pick?: string;
  tls?: "verify" | "insecure";
  http?: boolean;
  /** Server yang dipakai sekarang; ms null = belum diuji atau gagal. */
  server?: { name: string; type: string; ms: number | null; at: number | null } | null;
  /** Saat semua server gagal: alasan yang terlihat pada salah satunya. */
  why_first?: string;
}

export type Access = "blocked" | "open" | "unknown";

/** Hasil ukur terakhir (saat Uji atau sesudah tersambung), bukan keadaan saat ini. */
export interface EgressCheck {
  via: string;
  country?: string;
  ms?: number | null;
  at: number;
  internal?: { loopback: Access; metadata: Access };
}

export interface VpsPending {
  id: string;
  host: string;
  ssh_port: number;
}

export interface EgressStatus {
  /** null = tidak ada koneksi yang dipilih; panel tidak pernah memilihkan sendiri. */
  active: string | null;
  sources: EgressSource[];
  pending?: VpsPending[];
}

export interface EgressTest {
  id: string;
  via: string;
  direct: string;
  different: boolean;
  is_tor?: boolean;
}

export type SourceState = "ready" | "starting" | "stopped" | "missing" | "connecting" | "failing";

/** Tor membuka port sebelum rangkaiannya siap, jadi "siap" untuk Tor berarti bootstrap 100%. */
export function sourceReady(s: EgressSource): boolean {
  if (!s.alive) return false;
  return s.kind !== "tor" || (s.progress ?? 0) >= 100;
}

/** Keadaan koneksi itu sendiri, terlepas dari apakah sedang dipilih (lihat choice di proxyModel). */
export function liveState(s: EgressSource): SourceState {
  if (s.installed === false) return "missing";
  if (s.kind === "tor" && s.running && !sourceReady(s)) return "starting";
  if (sourceReady(s)) return "ready";
  if ((s.kind === "ssh" || s.kind === "proxy") && s.running) return s.why ? "failing" : "connecting";
  return "stopped";
}

/** Satu kesimpulan dari dua uji akses internal: satu saja terbuka = terbuka; "diblokir" hanya bila keduanya terbukti. */
export function internalAccess(c: EgressCheck | null | undefined): Access | null {
  if (!c?.internal) return null;
  const v = [c.internal.loopback, c.internal.metadata];
  return v.includes("open") ? "open" : v.every((x) => x === "blocked") ? "blocked" : "unknown";
}

/** Nama negara dari kode dua huruf dalam bahasa UI; kode apa adanya bila browser tidak mengenalnya. */
export function countryName(code: string | undefined, locale: string): string {
  if (!code || !/^[A-Z]{2}$/.test(code)) return "";
  try {
    return new Intl.DisplayNames([locale], { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}

// ---------------------------------------------------------------- formulir tambah (cermin validasi di server; server tetap memeriksa)

export type AddKind = "tor" | "ssh" | "custom";

export interface AddForm {
  kind: AddKind;
  id: string;
  host: string;
  user: string;
  ssh_port: string;
  key: string;
  fingerprint: string;
  scheme: string;
  up_port: string;
  password: string;
}

export const EMPTY_FORM: AddForm = { kind: "tor", id: "", host: "", user: "", ssh_port: "22", key: "", fingerprint: "", scheme: "http", up_port: "", password: "" };

const ID_RE = /^[a-z][a-z0-9-]{1,19}$/;
const HOST_RE = /^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?){0,8}$/;
const USER_RE = /^[A-Za-z_][A-Za-z0-9_.-]{0,31}$/;
const FP_RE = /^SHA256:[A-Za-z0-9+/]{43}$/;
const CRED_RE = /^[\x21-\x7e]{1,128}$/;
const KEY_RE = /^\/[A-Za-z0-9._/@+-]{1,200}$/;

const portOk = (v: string) => /^\d{1,5}$/.test(v) && Number(v) >= 1 && Number(v) <= 65535;

/** Kunci i18n kolom pertama yang salah, atau "" bila formulir sah. */
export function addProblem(f: AddForm): "" | "id" | "host" | "user" | "port" | "key" | "fingerprint" | "scheme" | "login" {
  if (f.id !== "" && !ID_RE.test(f.id)) return "id";
  if (f.kind === "tor") return "";
  if (f.kind === "ssh") {
    if (!HOST_RE.test(f.host)) return "host";
    if (!USER_RE.test(f.user)) return "user";
    if (!portOk(f.ssh_port)) return "port";
    if (!KEY_RE.test(f.key) || f.key.includes("..")) return "key";
    if (!FP_RE.test(f.fingerprint)) return "fingerprint";
    return "";
  }
  if (!["http", "https", "socks5"].includes(f.scheme)) return "scheme";
  if (!HOST_RE.test(f.host)) return "host";
  if (!portOk(f.up_port)) return "port";
  if (f.user !== "" && !(CRED_RE.test(f.user) && CRED_RE.test(f.password))) return "login";
  if (f.user === "" && f.password !== "") return "login";
  return "";
}

// ---------------------------------------------------------------- panduan VPS

export interface VpsForm {
  id: string;
  host: string;
  ssh_port: string;
}

export interface VpsScript extends VpsPending {
  user: string;
  setup: string;
  undo: string;
}

/** Nama wajib di panduan: dipakai juga untuk nama berkas kunci. */
export function vpsProblem(f: VpsForm, taken: string[]): "" | "id" | "taken" | "host" | "port" {
  if (!ID_RE.test(f.id)) return "id";
  if (taken.includes(f.id)) return "taken";
  if (!HOST_RE.test(f.host)) return "host";
  return portOk(f.ssh_port) ? "" : "port";
}

const RESULT_RE = /MACPANEL-PROXY v1 user=macpanel-[a-z0-9]{1,20} port=(?:-|[0-9]{1,5}(?:,[0-9]{1,5}){0,7}) hostkey=SHA256:[A-Za-z0-9+/]{43}/;

/** Tempelan memuat baris hasil? Baris yang terpotong lebar terminal tetap diterima, sama seperti di server. */
export const hasResult = (text: string) => RESULT_RE.test(text.trim().split(/\s+/).join(" ")) || RESULT_RE.test(text.replace(/[\r\n]+/g, ""));

/** Badan JSON untuk POST /api/egress/sources. Kolom yang tidak relevan untuk jenisnya tidak ikut terkirim. */
export function addBody(f: AddForm): Record<string, unknown> {
  const b: Record<string, unknown> = { kind: f.kind };
  if (f.id) b.id = f.id;
  if (f.kind === "ssh") Object.assign(b, { host: f.host, user: f.user, ssh_port: Number(f.ssh_port), key: f.key, fingerprint: f.fingerprint });
  if (f.kind === "custom") {
    Object.assign(b, { scheme: f.scheme, host: f.host, up_port: Number(f.up_port) });
    if (f.user) Object.assign(b, { user: f.user, password: f.password });
  }
  return b;
}
