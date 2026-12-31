import { t, type Key } from "../../i18n";
import type { Mode } from "./model";

/** `rule` 0: nothing on that page is checked. `field` "": every field. A `page` that ends with *: everything that begins like it. */
export interface BodyAllow { rule: number; page: string; field: string }
/** `chosen`: false = switched on by itself. `logged`: seconds that it was really checked in this mode. */
export interface BodySetting { site: string; mode: Mode; chosen: boolean; public: boolean; profile: string; allow: BodyAllow[]; logged: number }
/** One kind of finding in one field of one page. `allow`: the page as it can be allowed, "" = it cannot. `field`: "" = the whole submission, "?" = its name was not kept.
 *  `result`: low = accepted in any mode, would = refused once the site blocks, block = refused. `usual`: ordinary visitors send it as well, so nobody is blocked for it. */
export interface BodyFound { page: string; allow: string; field: string; kind: string; rules: number[]; n: number; last: number; result: "low" | "would" | "block"; usual: boolean }
export interface BodySkipped { big: number; fields: number; busy: number; encoded: number }
/** `why`, while it does not run: unused (no site needs it), stopped, stuck, missing (an older program), config. */
interface BodyState { running: boolean; why: string; limit: number; rules: string; more: boolean }
/** GET /api/sites/{name}/waf/body. `found`: null = the records cannot be read. */
export interface BodySite extends BodyState { site: BodySetting; found: BodyFound[] | null; skipped: BodySkipped }
export interface BodyRow extends Omit<BodySetting, "allow"> { would: number; blocked: number }
/** GET /api/waf/body. `read`: false = the records cannot be read, so `would` and `blocked` say nothing. */
export interface BodyAll extends BodyState { since: number; sites: BodyRow[]; counts: { checked: number; blocked: number; would: number; skipped: BodySkipped; dropped: number }; read: boolean }

const DAY = 86400;
/** As long as the trial of the isolation. */
export const ENOUGH = 7 * DAY;

/** How long something was checked, in whole days or hours: the minutes say nothing here. */
export function checkedFor(secs: number): string {
  if (secs >= 2 * DAY) return t("fmt.day", { n: Math.floor(secs / DAY) });
  return secs >= 3600 ? t("fmt.hour", { n: Math.floor(secs / 3600) }) : t("body.time.short");
}

const KINDS = ["sqli", "xss", "rce", "lfi", "rfi", "php", "java", "scanner", "session", "upload", "protocol", "other"];
export const kindLabel = (kind: string): string => t(`body.kind.${KINDS.includes(kind) ? kind : "other"}`);

/** The kind that a rule belongs to. The list of what is allowed only has numbers; the rules are numbered per kind (OWASP Core Rule Set). */
const FAMILIES: Record<number, string> = { 913: "scanner", 920: "protocol", 921: "protocol", 922: "protocol", 930: "lfi", 931: "rfi", 932: "rce", 933: "php", 934: "rce", 941: "xss", 942: "sqli", 943: "session", 944: "java" };
export const kindOf = (rule: number): string => FAMILIES[Math.floor(rule / 1000)] ?? "other";

export const fieldLabel = (field: string): string => (field === "" ? t("body.field.all") : field === "?" ? t("body.field.odd") : field);
/** The same inside a sentence. */
export const fieldText = (field: string): string => (field && field !== "?" ? t("body.to.field", { field }) : fieldLabel(field).toLowerCase());
/** What can be sent as the field: one without a usable name can only be allowed together with the others. */
export const fieldToAllow = (field: string): string => (field === "?" ? "" : field);

/** Which pages an entry covers, in words. */
export function whereText(page: string): string {
  if (page === "/*") return t("body.where.site");
  return page.endsWith("*") ? t("body.where.below", { page: page.slice(0, -1) }) : t("body.where.page", { page });
}

/** What was refused, or would be. */
export const refused = (found: readonly BodyFound[]): BodyFound[] => found.filter((x) => x.result !== "low");

export type Ready = "no" | "wait" | "yes" | "unread";
/** Whether a site that only logs can start to refuse. */
export function ready(d: Pick<BodySite, "site" | "found" | "more">): { state: Ready; text: string } {
  const time = checkedFor(d.site.logged);
  if (!d.found) return { state: "unread", text: t("body.ready.unread") };
  const n = refused(d.found).length;
  if (n > 0) return { state: "no", text: t("body.ready.noD", { n }) };
  if (d.site.logged < ENOUGH) return { state: "wait", text: t("body.ready.waitD", { time }) };
  return d.more ? { state: "wait", text: t("body.ready.moreD") } : { state: "yes", text: t("body.ready.yesD", { time }) };
}

/** One line about a site in the list of all of them. */
export function summary(s: BodyRow, read: boolean): string {
  const time = checkedFor(s.logged);
  if (s.mode === "off") return t("body.sum.off");
  if (!read) return t("body.sum.unread");
  if (s.mode === "block") return s.blocked > 0 ? t("body.sum.blocked", { n: s.blocked }) : t("body.sum.calm");
  const n = s.would + s.blocked;
  return n > 0 ? t("body.sum.would", { n }) : t(s.logged < ENOUGH ? "body.sum.wait" : "body.sum.ready", { time });
}

const WHY: Record<string, Key> = { config: "body.down.config", missing: "body.down.missing" };
/** Why nothing is checked now, and what follows from it. "" = it runs, or nobody needs it. */
export function downText(d: Pick<BodyState, "running" | "why">, effect: Key): string {
  return d.running || d.why === "unused" ? "" : `${t(WHY[d.why] ?? "body.down.stopped")} ${t(effect)}`;
}

export interface AllowedGroup { key: string; page: string; field: string; kind: string; rules: number[] }
/** The entries that were made with one press are one row again: the same page, field and kind. */
export function allowedGroups(list: readonly BodyAllow[]): AllowedGroup[] {
  const out = new Map<string, AllowedGroup>();
  for (const x of list) {
    const kind = x.rule === 0 ? "" : kindOf(x.rule);
    const key = `${x.page} ${x.field} ${kind}`;
    const g = out.get(key);
    if (g) g.rules.push(x.rule);
    else out.set(key, { key, page: x.page, field: x.field, kind, rules: [x.rule] });
  }
  return [...out.values()];
}
