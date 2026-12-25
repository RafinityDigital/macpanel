// Pure model (no React) for the connections in the Connections card. Tested in egressModel.test.ts.

export type SourceKind = "warp" | "tor" | "custom" | "proxy" | "old";

export interface EgressSource {
  id: string;
  /** old = leftover of a type that is no longer supported: never started, can only be deleted. */
  kind: SourceKind;
  /** Display name from the user; "" = use the id. */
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
  /** Reason code why the account is not connected (err.px.why_<code>), "" if there is none. */
  why?: string;
  check?: EgressCheck | null;
  /** Only for the type proxy (accounts or a subscription through mihomo). */
  mode?: "links" | "sub";
  count?: number;
  types?: Record<string, number>;
  /** Accounts that are not used: reason code (err.px.skip_<code>) -> count. */
  skipped?: Record<string, number>;
  updated?: number;
  usage?: { used?: number; total?: number; expire?: number };
  /** "auto" or the key of a server. */
  pick?: string;
  tls?: "verify" | "insecure";
  http?: boolean;
  /** The server in use now; ms null = not tested yet or failed. */
  server?: { name: string; type: string; host?: string; ms: number | null; at: number | null } | null;
  /** When all servers fail: the reason seen on one of them. */
  why_first?: string;
}

/** The last measurement (on Test or after connecting), not the current state. */
export interface EgressCheck {
  via: string;
  country?: string;
  ms?: number | null;
  at: number;
  /** false = same as the IP without a proxy (compared in full on the server); null = unknown. */
  different?: boolean | null;
}

export interface EgressStatus {
  /** null = no connection is chosen; the panel never chooses one on its own. */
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

/** Tor opens its port before its circuits are ready, so "ready" for Tor means bootstrap 100%. */
export function sourceReady(s: EgressSource): boolean {
  if (!s.alive) return false;
  return s.kind !== "tor" || (s.progress ?? 0) >= 100;
}

/** The state of the connection itself, regardless of whether it is chosen (see choice in proxyModel). */
export function liveState(s: EgressSource): SourceState {
  if (s.installed === false) return "missing";
  if (s.kind === "tor" && s.running && !sourceReady(s)) return "starting";
  if (sourceReady(s)) return "ready";
  if (s.kind === "proxy" && s.running) return s.why ? "failing" : "connecting";
  return "stopped";
}

/** Country name for a two-letter code in the UI language; the code as it is when the browser does not know it. */
export function countryName(code: string | undefined, locale: string): string {
  if (!code || !/^[A-Z]{2}$/.test(code)) return "";
  try {
    return new Intl.DisplayNames([locale], { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}

/** Measured: the exit IP is the same as the IP without a proxy. The cause is unknown (it can also be a VPN on the router). */
export const sameIp = (s: EgressSource) => s.check?.different === false;

// ---------------------------------------------------------------- add and edit forms (mirrors the validation on the server; the server still checks)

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

/** The i18n key of the first wrong field, or "" when the form is valid. */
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

/** The permanent id of a new connection, from its name. Same as proxyacct.slug in lab; the user does not have to fill it in. */
export function slug(name: string, taken: readonly string[]): string {
  const s = name.normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^[^a-z]+/, "").slice(0, 16).replace(/-+$/, "");
  const base = s.length > 1 ? s : "akun";
  let out = base;
  for (let n = 2; taken.includes(out) || RESERVED.includes(out); n++) out = `${base}-${n}`;
  return out;
}

/** JSON body for POST /api/egress/sources. Fields that are not relevant for the type are not sent. */
export function addBody(f: AddForm, taken: readonly string[]): Record<string, unknown> {
  const name = f.name.trim() || (f.kind === "custom" ? f.host.slice(0, NAME_MAX) : "");
  const b: Record<string, unknown> = { kind: f.kind };
  if (name) b.name = name;
  if (f.kind === "tor") return b;
  Object.assign(b, { id: slug(name, taken), scheme: f.scheme, host: f.host, up_port: Number(f.up_port) });
  if (f.user) Object.assign(b, { user: f.user, password: f.password });
  return b;
}
