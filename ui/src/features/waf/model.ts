import { t, type Key } from "../../i18n";

export type Mode = "log" | "block" | "off";
export interface WafSite { name: string; mode: Mode; rate: number; login: boolean; covered?: boolean }
export interface WafIP { ip: string; act: "deny" | "allow"; note: string; at: number; stopped?: number; last?: number; seen?: boolean }
export interface Visitor { ip: string; sites: string[]; n: number; last: number; ua: string; act: "deny" | "allow" | "" }
export interface Count { name: string; stopped: number; seen: number }
export interface Hit { site: string; ip: string; rule: string; verdict: string; n: number; last: number; path: string; ua: string }
export interface Waf { days: number; on: boolean; rates: number[]; sites: WafSite[]; ips: WafIP[]; by_rule: Count[]; by_site: Count[]; by_ip: Count[]; recent: Hit[]; visitors?: Visitor[] }

export const PERIODS = [1, 7, 30] as const;
export type Period = (typeof PERIODS)[number];
export const periodLabel = (d: Period): string => t(d === 1 ? "waf.p1" : d === 7 ? "waf.p7" : "waf.p30");

const RULES: Record<string, Key> = {
  scanner: "waf.rule.scanner", secret: "waf.rule.secret", traversal: "waf.rule.traversal", sqli: "waf.rule.sqli", xss: "waf.rule.xss", code: "waf.rule.code", ip: "waf.rule.ip", rate: "waf.rule.rate",
};
/** A rule of a newer server is shown by its id. */
export const ruleLabel = (rule: string): string => (Object.hasOwn(RULES, rule) ? t(RULES[rule]) : rule);

export const listed = (ips: readonly WafIP[], ip: string) => ips.find((x) => x.ip === ip);
/** Rough check for the form; the server decides. */
export const looksLikeIP = (s: string) => /^(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9a-f:]*:[0-9a-f:.]+)(?:\/\d{1,3})?$/i.test(s.trim());
/** The /64 of an IPv6 address: a device changes its address inside it all the time. "" for IPv4. */
export function net64(ip: string): string {
  if (!ip.includes(":") || ip.includes(".")) return "";
  const [head, tail] = ip.split("::");
  const a = head ? head.split(":") : [];
  const b = tail ? tail.split(":") : [];
  const all = ip.includes("::") ? [...a, ...Array<string>(Math.max(0, 8 - a.length - b.length)).fill("0"), ...b] : a;
  return `${all.slice(0, 4).join(":")}::/64`;
}
/** Tailscale gives every device a fixed address of its own, whatever its internet address is. */
export const isTailnet = (ip: string): boolean => /^100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\./.test(ip) || ip.startsWith("fd7a:115c:a1e0:");
export const isThisMac = (ip: string): boolean => ip === "127.0.0.1" || ip === "::1";
export const total = (rows: readonly Count[]) => rows.reduce((a, r) => ({ stopped: a.stopped + r.stopped, seen: a.seen + r.seen }), { stopped: 0, seen: 0 });
