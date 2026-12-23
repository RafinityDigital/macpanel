// Model murni (tanpa React) untuk koneksi di kartu Koneksi. Diuji di egressModel.test.ts.

export type SourceKind = "warp" | "tor" | "custom" | "proxy" | "old";

export interface EgressSource {
  id: string;
  /** old = sisa jenis yang tidak didukung lagi: tidak pernah dijalankan, hanya bisa dihapus. */
  kind: SourceKind;
  /** Nama tampil dari pengguna; "" = pakai id. */
  label?: string;
  port: number;
  alive: boolean;
  running: boolean;
  installed?: boolean;
  progress?: number;
  host?: string;
  scheme?: string;
  up_port?: number;
  login?: boolean;
  /** Kode alasan akun belum tersambung (err.px.why_<kode>), "" bila tidak ada. */
  why?: string;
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
  server?: { name: string; type: string; host?: string; ms: number | null; at: number | null } | null;
  /** Saat semua server gagal: alasan yang terlihat pada salah satunya. */
  why_first?: string;
}

/** Hasil ukur terakhir (saat Uji atau sesudah tersambung), bukan keadaan saat ini. */
export interface EgressCheck {
  via: string;
  country?: string;
  ms?: number | null;
  at: number;
  /** false = sama dengan IP tanpa proxy (dibandingkan utuh di server); null = tidak diketahui. */
  different?: boolean | null;
}

export interface EgressStatus {
  /** null = tidak ada koneksi yang dipilih; panel tidak pernah memilihkan sendiri. */
  active: string | null;
  sources: EgressSource[];
}

export interface EgressTest {
  id: string;
  via: string;
  direct: string;
  different: boolean | null;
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
  if (s.kind === "proxy" && s.running) return s.why ? "failing" : "connecting";
  return "stopped";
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

/** Sudah diukur: IP keluarnya sama dengan IP tanpa proxy. Sebabnya tidak diketahui (bisa juga VPN di router). */
export const sameIp = (s: EgressSource) => s.check?.different === false;

// ---------------------------------------------------------------- formulir tambah dan ubah (cermin validasi di server; server tetap memeriksa)

export interface AddForm {
  kind: "tor" | "custom";
  name: string;
  host: string;
  user: string;
  scheme: string;
  up_port: string;
  password: string;
}

export const EMPTY_FORM: AddForm = { kind: "tor", name: "", host: "", user: "", scheme: "http", up_port: "", password: "" };

const HOST_RE = /^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?){0,8}$/;
const CRED_RE = /^[\x21-\x7e]{1,128}$/;
const portOk = (v: string) => /^\d{1,5}$/.test(v) && Number(v) >= 1 && Number(v) <= 65535;
export const NAME_MAX = 40;

/** Kunci i18n kolom pertama yang salah, atau "" bila formulir sah. */
export function addProblem(f: AddForm): "" | "host" | "port" | "scheme" | "login" {
  if (f.kind === "tor") return "";
  if (!["http", "https", "socks5"].includes(f.scheme)) return "scheme";
  if (!HOST_RE.test(f.host)) return "host";
  if (!portOk(f.up_port)) return "port";
  if (f.user !== "" && !(CRED_RE.test(f.user) && CRED_RE.test(f.password))) return "login";
  if (f.user === "" && f.password !== "") return "login";
  return "";
}

const RESERVED = ["warp", "tor", "custom", "proxy"];

/** Id tetap untuk koneksi baru, dari namanya. Sama dengan proxyacct.slug di lab; pengguna tidak perlu mengisinya. */
export function slug(name: string, taken: readonly string[]): string {
  const s = name.normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^[^a-z]+/, "").slice(0, 16).replace(/-+$/, "");
  const base = s.length > 1 ? s : "akun";
  let out = base;
  for (let n = 2; taken.includes(out) || RESERVED.includes(out); n++) out = `${base}-${n}`;
  return out;
}

/** Badan JSON untuk POST /api/egress/sources. Kolom yang tidak relevan untuk jenisnya tidak ikut terkirim. */
export function addBody(f: AddForm, taken: readonly string[]): Record<string, unknown> {
  const name = f.name.trim() || (f.kind === "custom" ? f.host.slice(0, NAME_MAX) : "");
  const b: Record<string, unknown> = { kind: f.kind };
  if (name) b.name = name;
  if (f.kind === "tor") return b;
  Object.assign(b, { id: slug(name, taken), scheme: f.scheme, host: f.host, up_port: Number(f.up_port) });
  if (f.user) Object.assign(b, { user: f.user, password: f.password });
  return b;
}
