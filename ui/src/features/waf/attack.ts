import { fmtTime } from "../../api";
import { t, type Key } from "../../i18n";
import { serverNow } from "../../jobs";
import { count } from "../analytics/model";
import { timeLeft } from "./guard";

/** GET /api/sites/{name}/attack. `until`: 0 = until the owner ends it. `page`: visitors see the check page. `passed`: null = the program does not answer. `held`: about right, in steps of 50; 0 = fewer than that.
 *  `down`: since when the check page does not work, and then `why` (body.ts). */
export interface Attack { site: string; public: boolean; on: boolean; since: number; until: number; page: boolean; free: string[]; asked: number | null; passed: number | null; held: number; down: number; why: string }

/** The last part of the address that opens the Public tab of a site at this card. */
export const ATTACK_PART = "diserang";

export const TIMES = ["1h", "6h", "24h", "manual"] as const;
export type Time = (typeof TIMES)[number];
export const timeLabel = (x: Time): string => (x === "manual" ? t("attack.manual") : t("attack.hours", { n: parseInt(x, 10) }));

/** When it ends, and how. */
export function endText(d: Pick<Attack, "until">): string {
  if (!d.until) return t("attack.end.manual");
  return d.until - serverNow() < 60 ? t("attack.end.soon") : t("attack.end.at", { left: timeLeft(d.until), time: fmtTime(d.until) });
}

export const heldText = (n: number): string => (n > 0 ? t("attack.held", { n: count(n) }) : t("attack.held.few"));

const MAX_FREE = 50;
/** What is wrong with an address that should be excluded; null = nothing. The server decides, this only says it sooner. */
export function freeProblem(page: string, have: readonly string[]): Key | null {
  const p = page.trim();
  if (have.length >= MAX_FREE) return "attack.free.full";
  if (p === "/") return "attack.free.all";
  if (!/^\/[\p{L}\p{N}._~@:+=&!%()[\]/-]{1,199}$/u.test(p)) return "attack.free.bad";
  return have.includes(p) ? "attack.free.twice" : null;
}
