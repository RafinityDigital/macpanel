import { localeTag, t } from "../../i18n";
import { fmtDur } from "../../jobs";
import { num } from "../analytics/model";
import type { Engine } from "./engines";

/** One kind of query in one database. The server has replaced every value in it by a question mark. What an engine does not keep is null. */
export interface SlowQuery {
  db: string;
  text: string;
  hidden: boolean;
  count: number;
  total_ms: number;
  avg_ms: number;
  max_ms: number;
  rows_read: number | null;
  bytes_read: number | null;
  last: number | null;
  hint: "" | "scan" | "data";
}

/** GET /api/db/{engine}/slow. Reading it changes nothing on the engine. */
export interface SlowList {
  engine: Engine;
  state: "on" | "off" | "down" | "missing" | "denied" | "unsupported";
  /** login: the password or the account was refused. none: the panel has no password for it. rights: the account may sign in, but not read this. */
  why: "" | "own" | "login" | "none" | "rights" | "file";
  /** slow: only the runs above the limit are counted. all: every run of a query that was above it once. */
  counts: "slow" | "all";
  threshold: number;
  restart: boolean;
  sites: string[];
  can_on: boolean;
  can_off: boolean;
  can_clear: boolean;
  since: number | null;
  cut: boolean;
  more: number;
  items: SlowQuery[];
}

/** What the Slow queries card does. The action clear-log belongs to the log file of MySQL (SlowLog.tsx). */
export type SlowAction = "on" | "off" | "clear" | "grant";

/** Where links to the list land: #/database/lambat. */
export const SLOW_ID = "lambat";
export const toSlowList = () => document.getElementById(SLOW_ID)?.scrollIntoView?.({ block: "start" });

/** One setting of a database server, from GET /api/dbcfg/{engine}. */
export interface CfgKey {
  key: string;
  value: string;
  live: string;
  hint: string;
  /** long_query_time: what it becomes when the recording is turned on. */
  default?: string;
  /** slow_query_log of MySQL: the file it writes, and its bytes with the archives. No size: nothing to delete, or the file was chosen in the my.cnf of the owner. */
  file?: string;
  size?: number;
}

/** 8.4 ms, 430 ms, 12.4 s, 3m 05s. */
export function took(ms: number): string {
  if (ms < 1000) return `${num(ms < 10 ? Math.round(ms * 10) / 10 : Math.round(ms))} ms`;
  return ms < 60_000 ? `${seconds(ms / 1000)} s` : fmtDur(ms / 1000);
}

export const seconds = (s: number, digits = 1): string => s.toLocaleString(localeTag(), { maximumFractionDigits: digits });

/** Below this many seconds nearly every query is written down. The server refuses it as a new value, but it can still be there from before. */
export const LEAST = 0.1;
/** What the field of long_query_time checks itself. Same rule as MYSQL_KEYS in cli/labcli/dbcfg.py. */
export function limitCheck(value: string): { err: string; late: boolean; room: string } {
  const s = value.trim().replace(",", ".");
  const fits = s === "" || (/^\d{1,2}(\.\d)?$/.test(s) && Number(s) >= LEAST && Number(s) <= 60);
  const bad = t("db.cfg.log.bad");
  return { err: fits ? "" : bad, late: /^\d{0,2}\.?$/.test(s), room: bad };
}

/** The hint below long_query_time. The server says "0.500000". */
export const limitText = (live: string, range = t("manage.hint.sec60")): string => t("db.cfg.live", { hint: range, live: live && Number.isFinite(Number(live)) ? t("db.cfg.sec", { s: seconds(Number(live), 3) }) : "?" });

/** Up to this many characters a query is shown whole; a longer one starts with its beginning. */
export const TEXT_SHORT = 220;
export const shorten = (text: string): string => (text.length > TEXT_SHORT ? `${text.slice(0, TEXT_SHORT).trimEnd()} …` : text);
