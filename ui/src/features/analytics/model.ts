import { localeTag, t } from "../../i18n";
import { fmtClock } from "../../lib";
import { countryName } from "../warp/egressModel";

export interface NameCount { name: string; n: number }
export interface PageCount { path: string; n: number; views: number; e5: number; avg_ms: number; max_ms: number }
export interface SiteCount { site: string; req: number; views: number; visitors: number; bytes: number; e5: number; blocked: number }
export interface Request { t: number; site: string; ip: string; m: string; path: string; s: number; ms: number; cc: string; agent: string; bot: boolean; rule: string }
export type By = "from" | "country" | "browser" | "system" | "device" | "who" | "bot" | "status";
export interface Report {
  on: boolean; days: number; first: number; since: number; plain?: number; detail_days: number;
  requests: number; views: number; visitors: number; bytes: number; e4: number; e5: number; avg_ms: number; blocked: number;
  before: { requests: number; requests_now: number; views: number; views_now: number } | null;
  series: { t: number; req: number; views: number; e5: number }[];
  pages: PageCount[]; slow: PageCount[]; failing: PageCount[]; ips: { ip: string; n: number }[];
  by: Record<By, NameCount[]>; sites: SiteCount[]; recent: Request[];
}
export interface Storage { keep: number; keep_choices: number[]; raw: number; raw_choices: number[]; numbers: number; rows: number; raw_bytes: number; oldest: number; sites: string[] }

export const dateOf = (at: number): string => new Date(at * 1000).toLocaleDateString(localeTag(), { dateStyle: "medium" });
export const num = (x: number): string => x.toLocaleString(localeTag());
/** A number for a sentence: 1 stays a number, because that picks the singular form of the text. */
export const count = (x: number): string | number => (x === 1 ? 1 : num(x));

/** The label below a column: an hour, a day, the first day of a week, or a month. */
export function columnLabel(at: number, days: number): string {
  if (days === 1) return fmtClock(at, false);
  return new Date(at * 1000).toLocaleDateString(localeTag(), days === 365 ? { month: "short" } : { day: "numeric", month: "short" });
}

/** The change against the period before, in percent; null when there is nothing to compare with. */
export const change = (now: number, before: number): number | null => (before > 0 ? Math.round(((now - before) / before) * 100) : null);

export const share = (n: number, of: number): number => (of > 0 ? (n / of) * 100 : 0);
export const percent = (p: number): string => (p > 0 && p < 1 ? "<1%" : `${Math.round(p)}%`);

export const country = (code: string): string => (code === "T1" ? "Tor" : code === "XX" ? t("an.unknown") : countryName(code, localeTag()) || code);

const DEVICES = { desktop: "an.dev.desktop", phone: "an.dev.phone", tablet: "an.dev.tablet" } as const;

/** What the server sends as a name: "" for the rest of a long list, "?" when it was not recognized, otherwise the name itself or an id with a text. */
export function nameOf(kind: By, name: string): string {
  if (name === "") return t("an.rest");
  if (name === "?") return t(kind === "bot" ? "an.otherProgram" : "an.unknown");
  if (kind === "country") return country(name);
  if (kind === "device" && Object.hasOwn(DEVICES, name)) return t(DEVICES[name as keyof typeof DEVICES]);
  if (kind === "who") return t(name === "bot" ? "an.who.bot" : "an.who.human");
  return name;
}

/** Browser and system of one request; the server sends "?" for what it did not recognize. */
export const agentName = (agent: string): string => agent.split(" · ").map((x) => (x === "?" ? t("an.unknown") : x)).join(" · ");

// ISO 3166-1; the names come from the browser, in the language of the panel. T1 is how Cloudflare calls Tor.
const CODES =
  "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW T1";
export const countries = (): { code: string; name: string }[] => CODES.split(" ").map((code) => ({ code, name: country(code) })).sort((a, b) => a.name.localeCompare(b.name, localeTag()));
