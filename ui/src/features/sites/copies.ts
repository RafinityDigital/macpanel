import type { useT } from "../../i18n";
import { currentTld } from "../../i18n";
import { fmtTime } from "../../api";
import { fmtBytes } from "../../lib";
import type { Tone } from "../../ui";

/** One test copy from GET /api/sites/{name}/previews (internal/sites/preview.go). */
export interface CopyRow {
  name: string;
  parent: string;
  branch: string;
  /** "static" runs no app of its own, so it has nothing that could contact other services. */
  kind: string;
  state: "creating" | "ok" | "updating" | "failed" | "stuck" | "removing";
  commit: string;
  subject: string;
  created: number;
  updated: number;
  data: "copy" | "empty";
  uploads: boolean;
  size: number;
  /** 0 = closed, -1 = until it is turned off, otherwise the time it closes. */
  net_until: number;
  public: boolean;
  gone: boolean;
  old: boolean;
  /** Names of the keys in .env that were emptied. */
  blank: string[];
  error: string;
  /** The last job for this copy that this account may read; 0 = none. */
  job: number;
}
export interface Previews {
  limits: { site: number; mac: number; remind_days: number };
  auto: boolean;
  steps: string[];
  copies: CopyRow[];
  /** Copies on this Mac, of every site. */
  mac: number;
  hook: boolean;
  /** Where the last push came from when that is not the repository of the site; "" = nothing is wrong. */
  other_repo: string;
}
export interface Check {
  ok: boolean;
  why: string;
  kind: string;
  db: { engine: string; bytes: number };
  uploads: number;
  /** "big_db": its database is too large to copy. "no_access": an admin did not pick it for this operator. */
  warn: string[];
}

/** Whether this account gets what is in the database of the site. A limit that is reached is reported before this is, so the size counts as well: it is 0 for a
 *  database that was not picked. An SQLite file comes with the site. */
export const dbPicked = (c: Check) => c.db.engine === "sqlite" || c.db.bytes > 0 || c.warn.includes("real_data");

/** A database on another server is never copied, but such a site can have a copy that starts empty. */
export const canCopy = (c: Check) => c.ok || c.why === "remote_db";

type T = ReturnType<typeof useT>;

export const hostOf = (name: string) => `${name}.${currentTld()}`;
export const copyBusy = (c: Pick<CopyRow, "state">) => c.state === "creating" || c.state === "updating" || c.state === "removing";

const TONE: Record<CopyRow["state"], Tone> = { creating: "info", ok: "ok", updating: "info", failed: "bad", stuck: "bad", removing: "info" };

/** The chip of a copy, here and in the list of sites. */
export function copyState(c: { state: string; old?: boolean }, t: T): { tone: Tone; text: string } {
  if (c.state === "ok" && c.old) return { tone: "warn", text: t("prv.st.old") };
  const state = (c.state in TONE ? c.state : "stuck") as CopyRow["state"];
  return { tone: TONE[state], text: t(`prv.st.${state}`) };
}

export const dataText = (c: CopyRow, t: T) => `${t(c.data !== "empty" ? "prv.data.copy" : c.uploads ? "prv.data.files" : "prv.data.fresh", { host: hostOf(c.parent) })}${c.size > 0 ? ` · ${t("prv.disk", { size: fmtBytes(c.size) })}` : ""}`;

/** "" while its app cannot reach other services. */
export const netText = (c: CopyRow, t: T) => (c.net_until === 0 ? "" : c.net_until < 0 ? t("prv.netOn") : t("prv.netTo", { time: fmtTime(c.net_until) }));

/** The limit that is reached; "" = there is room for one more. */
export function fullText(d: Previews, t: T): string {
  if (d.limits.site > 0 && d.copies.length >= d.limits.site) return t("prv.full.site", { max: d.limits.site });
  return d.limits.mac > 0 && d.mac >= d.limits.mac ? t("prv.full.mac", { max: d.limits.mac }) : "";
}
