// Pure model (no React) for the layout of the Proxy tab: what is in use, what may be done. Tested in proxyModel.test.ts.
import { canSysproxy, foreignServices, fullTunnel, type AppProxy, type IpCheck, type WarpStatus } from "./model";
import { liveState, sameIp, sourceReady, type EgressSource, type EgressStatus } from "./egressModel";
import { tunEngaged, type TunStatus } from "./tunModel";

/** The name the user reads: their own choice, then the standard name or the id. */
export const sourceName = (s: Pick<EgressSource, "id" | "kind" | "label">) => s.label || (s.kind === "warp" ? "Cloudflare WARP" : s.kind === "tor" ? "Tor" : s.id);

/** via = goes out through the chosen connection; down = on but the connection does not answer; held = the same, but strict mode holds it; foreign = macOS uses
 *  another proxy; direct = without a proxy; outside = the panel's proxy is off, but WARP holds all traffic because it was turned on from its app; starting,
 *  paused, unknown = only for the All apps coverage. */
export type Exit = "via" | "down" | "held" | "foreign" | "direct" | "outside" | "starting" | "paused" | "unknown";
/** Which apps go through the proxy. "all" always wins: while it is on, the system proxy below it changes nothing. */
export type Cover = "system" | "all";

export interface ProxyView {
  chosen: EgressSource | null;
  on: boolean;
  ready: boolean;
  exit: Exit;
  cover: Cover | null;
}

/** Can the chosen connection serve the system proxy? WARP as a full tunnel does not provide the port for it. */
export const sysReady = (v: ProxyView, w: WarpStatus) => v.ready && (v.chosen?.kind !== "warp" || canSysproxy(w));

/** WARP connected in DNS mode does not provide a proxy, so its readiness is read from the WARP status, not from the port alone. */
export function isReady(s: EgressSource, w: WarpStatus): boolean {
  return s.kind === "warp" ? canSysproxy(w) || fullTunnel(w) : sourceReady(s);
}

const TUN_EXIT: Partial<Record<TunStatus["state"], Exit>> = { starting: "starting", held: "held", waiting: "paused", unknown: "unknown" };

export function proxyView(w: WarpStatus, e: EgressStatus, tun?: TunStatus | null): ProxyView {
  if (tun && tunEngaged(tun)) {
    const used = e.sources.find((s) => s.id === (tun.source ?? e.active)) ?? null;
    return { chosen: used, on: true, ready: !!used && isReady(used, w), exit: TUN_EXIT[tun.state] ?? (tun.answers === false ? (tun.strict ? "held" : "down") : "via"), cover: "all" };
  }
  const chosen = e.sources.find((s) => s.id === e.active) ?? null;
  const on = w.sysproxy.enabled;
  const ready = !!chosen && isReady(chosen, w);
  return { chosen, on, ready, exit: on ? (ready ? "via" : w.sysproxy.strict ? "held" : "down") : foreignServices(w).length ? "foreign" : fullTunnel(w) ? "outside" : "direct", cover: on ? "system" : null };
}

/** What is included in the All apps coverage. maybe = only known after the panel has tested it while turning on. */
export const udpWith = (s: EgressSource | null): "both" | "tcp" | "maybe" => (s?.kind === "warp" ? "both" : s?.kind === "tor" ? "tcp" : "maybe");

/** One state per row. Order: what is broken, what does not change the IP, then the mark of the choice. */
export type RowState = "old" | "live" | "exposed" | "used" | "chosen" | "ready";

export function rowState(s: EgressSource, w: WarpStatus, v: ProxyView): RowState {
  if (s.kind === "old") return "old";
  if (!isReady(s, w)) return "live";
  if (s.kind === "warp" && v.exit === "outside") return "used";
  if (sameIp(s)) return "exposed";
  if (s.id !== v.chosen?.id) return "ready";
  // On but paused, held, or not answering: Status says so, so the row must not claim to be in use.
  return v.exit === "via" ? "used" : "chosen";
}

/** The proxy still goes through this connection, so the proxy must be turned off before it can be deleted. Same as the refusal in lab. */
export function carriesProxy(s: EgressSource, w: WarpStatus, e: EgressStatus, tun?: TunStatus | null): boolean {
  if (tunEngaged(tun) && s.id === (tun?.source ?? e.active)) return true;
  return w.sysproxy.enabled && (s.id === e.active || w.sysproxy.services.some((x) => x.enabled && x.port === s.port));
}

/** The details open on their own when there is something to do in them. */
export function needsAttention(s: EgressSource, w: WarpStatus, e: EgressStatus): boolean {
  if (s.kind === "old") return false;
  if (s.kind === "warp" && (!w.registered || !w.mode_safe)) return true;
  return s.id === e.active && !isReady(s, w) && liveState(s) !== "starting";
}

/** The last known exit IP of the path in use; never measured on its own when the page refreshes. */
export function knownIp(v: ProxyView, ip: IpCheck | null): { ip: string; at: number } | null {
  if (v.exit === "direct" || v.exit === "outside") return ip?.direct.ip ? { ip: ip.direct.ip, at: ip.at } : null;
  if (v.exit !== "via" || !v.chosen) return null;
  const c = v.chosen.check;
  const last = c ? { ip: c.via, at: c.at } : null;
  if (ip && ip.source === v.chosen.id && ip.proxy.ip && (!last || ip.at >= last.at)) return { ip: ip.proxy.ip, at: ip.at };
  return last;
}

/** An IP measurement older than this is no longer shown as the current IP; the network may have changed. */
export const freshIp = (at: number, now: number) => now - at < 15 * 60;

/** Docker apps whose switch is still on from the old card. */
export const appsStillOn = (apps: AppProxy[] | undefined) => (apps ?? []).filter((a) => a.uses_warp);
