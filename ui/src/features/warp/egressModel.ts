// Model murni (tanpa React) untuk kartu Sumber proxy. Diuji di egressModel.test.ts.

export type SourceKind = "warp" | "tor" | "ssh" | "custom";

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
}

export interface EgressStatus {
  active: string;
  sources: EgressSource[];
}

export interface EgressTest {
  id: string;
  via: string;
  direct: string;
  different: boolean;
  is_tor?: boolean;
}

export type SourceState = "active" | "ready" | "starting" | "stopped" | "missing";

/** Tor membuka port sebelum rangkaiannya siap, jadi "siap" untuk Tor berarti bootstrap 100%. */
export function sourceReady(s: EgressSource): boolean {
  if (!s.alive) return false;
  return s.kind !== "tor" || (s.progress ?? 0) >= 100;
}

export function sourceState(s: EgressSource, active: string): SourceState {
  if (s.installed === false) return "missing";
  if (s.id === active) return "active";
  if (s.kind === "tor" && s.running && !sourceReady(s)) return "starting";
  if (sourceReady(s)) return "ready";
  return "stopped";
}

/** Keadaan sumber itu sendiri, terlepas dari apakah sedang dipakai (kartu menampilkan "Dipakai" terpisah). */
export function liveState(s: EgressSource): Exclude<SourceState, "active"> {
  return sourceState(s, "") as Exclude<SourceState, "active">;
}

/** Boleh dijadikan aktif: siap dan belum aktif. */
export function canUse(s: EgressSource, active: string): boolean {
  return s.id !== active && sourceReady(s);
}

/** Boleh dihapus: bukan WARP dan bukan yang sedang aktif. */
export function canRemove(s: EgressSource, active: string): boolean {
  return s.kind !== "warp" && s.id !== active;
}

export function canStartStop(s: EgressSource): boolean {
  return s.kind !== "warp" && s.installed !== false;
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
