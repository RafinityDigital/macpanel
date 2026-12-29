import type { Tone } from "../../ui";

/** Output of `macpanel sys dns`. Codes only; the sentences are in i18n (system.dns.*). */
export type MacCause = "local" | "remote" | "nodnsmasq" | "noresolver" | "elsewhere" | "norecord" | "address" | "cache" | "hosts";
export type NetCause = "absent" | "stopped" | "local" | "stale" | "norecord" | "nodnsmasq" | "otherserver" | "noroute";
export interface DnsStep {
  code: "edit" | "restart" | "install" | "lock" | "resolver" | "flush" | "route";
  cmd?: string;
  ip?: string;
  zone?: string;
}
interface Side<S, C> {
  state: S;
  ip: string | null;
  server: string | null;
  port: number | null;
  cause: C | null;
  steps: DnsStep[];
}
export type MacSide = Side<"ok" | "down" | "wrong", MacCause>;
export type NetSide = Side<"ok" | "down" | "wrong" | "off", NetCause> & { route: "set" | "none" | "unknown" };
export interface DnsReport {
  tld: string;
  mac: MacSide;
  tailnet: NetSide;
  sites: { total: number; bad: { name: string; where: "mac" | "tailnet"; ip: string | null }[] };
  config: string[];
  resolver: string | null;
  tailscale_ip: string | null;
}

export const badSites = (d: DnsReport) => new Set(d.sites.bad.map((b) => b.name)).size;

/** The answer sentence at the top of the card. An unused Tailscale is not a fault. */
export function headline(d: DnsReport): string {
  const mac = d.mac.state === "ok";
  const net = d.tailnet.state === "ok" || d.tailnet.state === "off";
  if (!mac && d.tailnet.state === "off") return "system.dns.h.macBad";
  if (!mac && !net) return "system.dns.h.allBad";
  if (!mac) return "system.dns.h.macBad";
  if (!net) return "system.dns.h.netBad";
  if (d.sites.bad.length) return "system.dns.h.sites";
  return d.tailnet.state === "off" ? "system.dns.h.mac" : "system.dns.h.both";
}

export function chip(s: MacSide | NetSide): { tone: Tone; key: string } {
  if (s.state === "ok") return { tone: "ok", key: "system.dns.c.ok" };
  if (s.state === "off") return { tone: "mute", key: s.cause === "absent" ? "system.dns.c.absent" : "system.dns.c.stopped" };
  if (s.state === "wrong") return { tone: "bad", key: "system.dns.c.wrong" };
  return { tone: "bad", key: s.cause === "noroute" ? "system.dns.c.noroute" : "system.dns.c.down" };
}

/** Who answers on this Mac: the local resolver, another server, or the built-in DNS of macOS (without /etc/resolver). */
export const macVia = (s: MacSide) => (!s.server ? "system" : s.server.startsWith("127.") ? "local" : "other");
