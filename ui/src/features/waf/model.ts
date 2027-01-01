import { t, type Key } from "../../i18n";
import type { Auto, Urgent } from "./guard";

export type Mode = "log" | "block" | "off";
export interface WafSite { name: string; mode: Mode; rate: number; login: boolean; covered?: boolean }
export type Kind = "ip" | "ua" | "path" | "country";
export interface WafIP { ip: string; act: "deny" | "allow"; note: string; at: number; sites?: string[]; stopped?: number; last?: number; seen?: boolean }
export interface WafBlock { id: string; kind: Exclude<Kind, "ip">; act: "deny" | "only"; value: string; note: string; at: number; sites?: string[]; stopped?: number; last?: number }
export interface Visitor { ip: string; sites: string[]; n: number; last: number; ua: string; act: "deny" | "allow" | "mixed" | ""; /** refused, because it is a known bad address */ list?: boolean; cc?: string }
export interface Count { name: string; stopped: number; seen: number }
export interface Hit { site: string; ip: string; rule: string; verdict: string; n: number; last: number; path: string; ua: string; cc?: string }
export interface Waf { days: number; on: boolean; rates: number[]; sites: WafSite[]; ips: WafIP[]; by_rule: Count[]; by_site: Count[]; by_ip: Count[]; recent: Hit[]; visitors?: Visitor[]; blocks?: WafBlock[]; series?: { t: number; stopped: number; seen: number }[]; by_country?: Count[]; paths?: { name: string; n: number }[]; detail_days?: number; damaged?: string; auto?: Auto; urgent?: Urgent; /** requests that the check page held back: about right, and in none of the other numbers */ held?: number }

export const PERIODS = [1, 7, 30, 90, 365] as const;
export type Period = (typeof PERIODS)[number];
const LABELS: Record<Period, Key> = { 1: "waf.p1", 7: "waf.p7", 30: "waf.p30", 90: "waf.p90", 365: "waf.p365" };
export const periodLabel = (d: Period): string => t(LABELS[d]);

const RULES: Record<string, Key> = {
  scanner: "waf.rule.scanner", secret: "waf.rule.secret", traversal: "waf.rule.traversal", sqli: "waf.rule.sqli", xss: "waf.rule.xss", code: "waf.rule.code", ip: "waf.rule.ip", rate: "waf.rule.rate", ua: "waf.rule.ua", path: "waf.rule.path", country: "waf.rule.country", auto: "waf.rule.auto", list: "waf.rule.list", check: "waf.rule.check", body: "body.title",
};
/** A rule of a newer server is shown by its id. */
export const ruleLabel = (rule: string): string => (Object.hasOwn(RULES, rule) ? t(RULES[rule]) : rule);

/** Refused because of the Block list tab (the list itself, the automatic blocking, or the known bad addresses), not because of a rule or a limit that is set per site. */
export const listRule = (rule: string): boolean => rule === "auto" || rule === "list" || (["ip", "ua", "path", "country"] satisfies Kind[] as string[]).includes(rule);

/** One row of the block list, whatever it blocks. */
interface Row { kind: Kind; act: "deny" | "allow" | "only"; value: string; note: string; at: number; sites: string[]; stopped?: number; last?: number; seen?: boolean }
/** `twin`: the same thing has another row, for other sites. `but`: the sites where that one decides something else. */
export interface Entry extends Row { key: string; twin: boolean; but: string[] }

/** The newest first; the rows about the same thing stay together, the one for all sites on top. */
export function entries(d: Pick<Waf, "ips" | "blocks">): Entry[] {
  const groups = new Map<string, Row[]>();
  for (const x of [...d.ips.map((i) => ({ ...i, kind: "ip" as const, value: i.ip })), ...(d.blocks ?? [])]) {
    const what = `${x.kind} ${x.value.toLowerCase()}`;
    groups.set(what, [...(groups.get(what) ?? []), { ...x, sites: x.sites ?? [] }]);
  }
  const newest = (rows: Row[]) => Math.max(...rows.map((x) => x.at));
  return [...groups].sort(([, a], [, b]) => newest(b) - newest(a)).flatMap(([what, rows]) =>
    rows.sort((a, b) => Number(a.sites.length > 0) - Number(b.sites.length > 0) || b.at - a.at).map((x) => ({
      ...x, key: `${what} ${x.act} ${x.sites.length > 0}`, twin: rows.length > 1, but: x.sites.length ? [] : rows.filter((y) => y.act !== x.act).flatMap((y) => y.sites),
    })));
}

/** An address or a range as a number; null when it is neither. */
function bits(s: string): { v6: boolean; n: bigint; len: number } | null {
  const [ip, len] = s.split("/");
  const v6 = ip.includes(":");
  const [head, tail] = ip.split("::");
  const part = (x?: string) => (x ? x.split(v6 ? ":" : ".") : []);
  const a = part(head);
  const b = part(tail);
  const all = ip.includes("::") ? [...a, ...Array<string>(Math.max(0, 8 - a.length - b.length)).fill("0"), ...b] : a;
  const [count, size] = v6 ? [8, 16] : [4, 8];
  if (all.length !== count || !all.every((x) => (v6 ? /^[0-9a-f]{1,4}$/i : /^\d{1,3}$/).test(x))) return null;
  return { v6, n: all.reduce((r, x) => (r << BigInt(size)) | BigInt(parseInt(x, v6 ? 16 : 10)), 0n), len: len === undefined ? count * size : Number(len) };
}

/** What the list says about an address on one site, decided like nginx (verdict in internal/traffic/visitors.go): an entry for the site goes before one for all
 *  sites, then the narrowest range that holds the address. "" = not on the list. */
export function listed(ips: readonly WafIP[], ip: string, site: string): WafIP["act"] | "" {
  const at = bits(ip);
  let best = -1;
  let act: WafIP["act"] | "" = "";
  if (!at) return act;
  for (const x of ips) {
    const net = bits(x.ip);
    const own = !!x.sites?.includes(site);
    if (!net || net.v6 !== at.v6 || (!own && x.sites?.length)) continue;
    const rest = BigInt((net.v6 ? 128 : 32) - net.len);
    const rank = net.len + (own ? 1000 : 0);
    if (rank > best && net.n >> rest === at.n >> rest) [best, act] = [rank, x.act];
  }
  return act;
}
/** The sites that let this address in by an entry of their own, also after it is blocked for all of them. */
export const openTo = (d: Pick<Waf, "ips" | "sites">, ip: string): string[] => {
  const own = d.ips.filter((x) => x.sites?.length);
  return d.sites.map((s) => s.name).filter((s) => listed(own, ip, s) === "allow");
};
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
