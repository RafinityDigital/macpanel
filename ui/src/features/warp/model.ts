// Pure model (no React) for the Proxy tab. Tested in model.test.ts.

export type WarpState = "connected" | "connecting" | "disconnected" | "unavailable";

export interface WarpStatus {
  installed: boolean;
  cli: boolean;
  registered: boolean;
  state: WarpState;
  reason: string;
  mode: string;
  mode_raw: string;
  mode_safe: boolean;
  /** A full tunnel set up by All apps; put back into Proxy mode when it is turned off. */
  full?: boolean;
  proxy_port: number;
  proxy_alive: boolean;
  sysproxy: {
    enabled: boolean;
    services: { service: string; enabled: boolean; server: string; port: number; foreign: boolean }[];
    guard: boolean;
    /** Strict mode: a dead connection holds the traffic, the system proxy is not turned off. */
    strict?: boolean;
    held?: { at: number } | null;
    bypass: string[];
    auto_off?: { at: number } | null;
    last_off?: { off_at: number; on_at: number | null } | null;
  };
  safe_modes: string[];
  proxy_url: string;
  docker_proxy_url: string;
}

export interface IpSide {
  ip: string;
  colo: string;
  warp: string;
  error: string;
}

export interface IpCheck {
  /** Id of the tested connection; null when none is chosen (only the direct path is checked). */
  source: string | null;
  /** Without a proxy. That does not mean the home IP: the router may use a VPN of its own. */
  direct: IpSide;
  proxy: IpSide;
  hidden: boolean;
  /** One of the paths failed: they cannot be compared. An old panel does not send this; ipVerdict works it out again. */
  unknown?: boolean;
  at: number;
}

export type IpVerdict = "hidden" | "notHidden" | "unknown";

/** The verdict of the IP check. A failed path is no proof of a leaked IP, so the result is "can't tell", not red. */
export function ipVerdict(ip: IpCheck): IpVerdict {
  if (ip.hidden) return "hidden";
  if (ip.unknown ?? !(ip.direct.ip && ip.proxy.ip)) return "unknown";
  return "notHidden";
}

export const IP_VERDICT_TONE = { hidden: "ok", notHidden: "warn", unknown: "warn" } as const;

export type Phase = "notinstalled" | "unregistered" | "unsafe" | "off" | "connecting" | "dns" | "ready" | "full";

/** One word for the state of WARP. The order matters: an unsafe mode is more important than being connected or not. */
export function phase(w: WarpStatus): Phase {
  if (!w.installed || !w.cli) return "notinstalled";
  if (!w.registered) return "unregistered";
  if (!w.mode_safe) return "unsafe";
  if (w.state === "connecting") return "connecting";
  if (w.state !== "connected") return "off";
  if (w.full) return "full";
  return w.mode === "proxy" && w.proxy_alive ? "ready" : "dns";
}

/** WARP is ready for the system proxy: connected, in proxy mode, and its port is serving. Other connections: see isReady in proxyModel. */
export function canSysproxy(w: WarpStatus): boolean {
  return w.state === "connected" && w.mode === "proxy" && w.proxy_alive;
}

/** Full tunnel, set up by the panel or from the WARP app: can carry All apps, but has no port for the system proxy. */
export const fullTunnel = (w: WarpStatus) => w.state === "connected" && w.mode === "warp";

export function foreignServices(w: WarpStatus): string[] {
  return w.sysproxy.services.filter((s) => s.foreign).map((s) => s.service);
}

export const PHASE_TONE: Record<Phase, "ok" | "warn" | "bad" | "mute" | "info"> = {
  notinstalled: "mute",
  unregistered: "warn",
  unsafe: "bad",
  off: "mute",
  connecting: "info",
  dns: "warn",
  ready: "ok",
  full: "ok",
};

/** A row of `macpanel warp app status`. `uses_warp` = uses the proxy of the panel, through any connection (the old name is kept). */
export interface AppProxy {
  id: string;
  name: string;
  state: string;
  supported: boolean;
  available: boolean;
  reason: string;
  uses_warp: boolean;
  other: boolean;
  value: string;
  login: boolean;
  reachable: boolean | null;
  kind?: "compose";
  external?: boolean;
  services?: string[];
}

/** How long the notice "was off, restart the browser" is shown after the system proxy is back on. */
export const BACK_ON_NOTICE_S = 6 * 3600;

/** The guard had turned the system proxy off and it came back on recently: returns that period while it is still relevant, otherwise null. */
export function recentOutage(sp: WarpStatus["sysproxy"], nowS: number): { from: number; to: number } | null {
  const lo = sp.last_off;
  if (!sp.enabled || !lo || typeof lo.off_at !== "number" || typeof lo.on_at !== "number") return null;
  if (lo.on_at < lo.off_at || nowS - lo.on_at > BACK_ON_NOTICE_S || nowS < lo.on_at - 60) return null;
  return { from: lo.off_at, to: lo.on_at };
}
