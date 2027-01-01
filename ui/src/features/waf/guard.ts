import { t, type Key } from "../../i18n";
import { serverNow } from "../../jobs";
import { fmtUptime } from "../../lib";
import { country, count } from "../analytics/model";
import { sourceName } from "./lists";
import { ruleLabel, type Mode } from "./model";

/** An address that the panel blocked by itself; for IPv6 its /64. `why`: what it did most, "" = not known any more. */
export interface Ban { ip: string; cc: string; at: number; until: number; again: boolean; why: string; sites: string[]; n: number }
/** The IPv4 address of this home on the internet, which is not blocked by itself while `on`. "" = not known, and then `why`: vpn, offline (Cloudflare does not answer), or never (no site is open, so nobody was asked). `at`: when it was asked for. */
export interface Home { on: boolean; ip: string; at: number; why: string }
/** `limit`: signs of an attack within five minutes. `error`: why a new address could not be blocked, in the words of the server. */
export interface Auto { on: boolean; limit: number; bans: Ban[]; home?: Home; error: string }
export const LIMITS = [10, 20, 50] as const;

/** maint: visitors get the maintenance page on every public address. cut: no public address leads to this Mac any more. */
export type Level = "" | "maint" | "cut";
export interface Urgent { level: Level; at: number }
export interface OpenSite { site: string; url: string; kind: "fixed" | "temp"; forever: boolean }
/** GET /api/public/emergency. `lost`: sites that do not open again by themselves, because their time limit went on. */
export interface Emergency extends Urgent { open: OpenSite[]; lost: string[] }

/** One request that counted. `status`: 0 = only written down. `field` and `kind`: of what was sent in a form (body.ts). */
export interface Sign { t: number; site: string; what: string; path: string; status: number; field?: string; kind?: string }
export type EventKind = "block" | "again" | "release" | "expire" | "auto_on" | "auto_off" | "limit" | "maint" | "cut" | "normal" | "open" | "close" | "mode" | "list" | "body" | "body_allow" | "body_revoke" | "attack" | "attack_free" | "lists";
/** What `why` holds depends on the kind: the sign that counted most, what became of a released address, the new mode of a site or of its forms, what was done to the block list
 *  or to the lists of known bad addresses, and for how long the visitors of a site under attack are checked.
 *  `what`: the browser, page or country in the block list, the page whose forms are allowed, or the sources of the lists. `user`: "" = by itself, or from the Terminal. */
export interface GuardEvent { id: string; t: number; kind: EventKind; ip?: string; cc?: string; sites?: string[]; n?: number; until?: number; why?: string; what?: string; user?: string; signs?: Sign[] }
export interface GuardEvents { days: number; events: GuardEvent[]; more: boolean }

const SIGNS: Record<string, Key> = { login: "guard.sign.login", missing: "guard.sign.missing", form: "guard.sign.form" };
/** What counted against an address: a rule of the WAF, a failed sign-in, a page that is not there, or what it sent in forms. */
export const signLabel = (what: string): string => (!what ? t("guard.sign.none") : Object.hasOwn(SIGNS, what) ? t(SIGNS[what]) : ruleLabel(what));

/** Whole hours without "0 minutes". */
const span = (s: number): string => (s > 0 && s % 3600 === 0 ? t("fmt.hour", { n: s / 3600 }) : fmtUptime(s));

/** How long an address stays blocked. The end can lie a moment back: the list is tidied every now and then. */
export function timeLeft(until: number, now = serverNow()): string {
  const s = until - now;
  return s <= 0 ? t("guard.auto.soon") : s < 60 ? t("guard.auto.minute") : span(Math.ceil(s / 60) * 60);
}

const MODES: Record<Mode, Key> = { log: "waf.mode.log", block: "waf.mode.block", off: "waf.mode.off" };
/** Kinds whose sentence depends on `why`. */
const BY_WHY: Partial<Record<EventKind, readonly string[]>> = { release: ["allow", "block", "home"], open: ["temp", "fixed"], list: ["block", "allow", "remove", "add"], attack: ["1h", "6h", "24h", "manual", "off"], lists: ["on", "off", "sources"] };

/** What happened, in one line. */
export function eventTitle(e: GuardEvent): string {
  const why = e.why ?? "";
  const key = `guard.ev.${e.kind}${BY_WHY[e.kind]?.includes(why) ? `.${why}` : ""}`;
  const mode = (e.kind === "mode" || e.kind === "body") && Object.hasOwn(MODES, why) ? t(MODES[why as Mode]) : why;
  const s = t(key, { ip: e.ip || (e.what && /^[A-Z][A-Z0-9]$/.test(e.what) ? country(e.what) : e.what) || "", time: span((e.until ?? 0) - e.t), n: count(e.n ?? 0), mode });
  return s === key ? e.kind : s; // a kind of a newer server is shown by its id
}

/** The line below it: why, and from which country, or which lists. */
export const eventDetail = (e: GuardEvent): string =>
  [e.kind === "block" || e.kind === "again" ? signLabel(e.why ?? "") : "", e.kind === "lists" && e.what ? e.what.split(",").map(sourceName).join(", ") : "", e.cc ? country(e.cc) : ""].filter(Boolean).join(" · ");

export const FACETS: { id: string; label: Key; kinds: EventKind[] }[] = [
  { id: "blokir", label: "guard.hist.f.block", kinds: ["block", "again", "release", "expire"] },
  { id: "darurat", label: "guard.hist.f.urgent", kinds: ["maint", "cut", "normal"] },
  { id: "publik", label: "guard.hist.f.public", kinds: ["open", "close", "attack", "attack_free"] },
  { id: "aturan", label: "guard.hist.f.rules", kinds: ["auto_on", "auto_off", "limit", "mode", "list", "body", "body_allow", "body_revoke", "lists"] },
];

/** The first names of a long list, and how many are left. */
export const someNames = (names: readonly string[], most = 5): string =>
  names.length > most + 1 ? t("guard.names", { names: names.slice(0, most).join(", "), n: names.length - most }) : names.join(", ");

/** What becomes of the open addresses once everything is cut off and opened again. */
export function afterCut(e: Pick<Emergency, "open" | "lost">): { same: string[]; fresh: string[]; lost: string[] } {
  const temp = e.open.filter((x) => x.kind === "temp");
  return {
    same: e.open.filter((x) => x.kind === "fixed").map((x) => x.url.replace("https://", "") || x.site),
    fresh: temp.filter((x) => x.forever && !e.lost.includes(x.site)).map((x) => x.site),
    lost: [...new Set([...temp.filter((x) => !x.forever).map((x) => x.site), ...e.lost])],
  };
}

/** POST /api/sites/{name}/waf/test: one harmless example per rule, sent by this Mac to itself. */
export interface GuardTest { ok: boolean; mode: Mode; auto: boolean; checks: { id: string; result: "stopped" | "logged" | "passed" | "off" | "error" }[] }
