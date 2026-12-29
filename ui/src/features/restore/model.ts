/** Restore from a backup: types from `macpanel restore list|show` and the selection rules. No guessing: an unknown database pair must be chosen by the user. */

export interface BackupRow {
  loc: string;
  disk: string;
  name: string;
  at: number;
  size: number;
  /** Its disk is mounted right now. */
  available: boolean;
  /** false: the marker file (SHA256SUMS) or the content is missing, so it cannot be used. */
  complete: boolean;
  /** Being written right now, so not complete yet. */
  making?: boolean;
  /** Made by an old version of MacPanel: without the lists of packages, workers and cron jobs. */
  old: boolean;
  /** Contains the encrypted .env archive. */
  secrets: boolean;
  /** Database engines that are not included (partial backup). */
  skipped?: string[];
}

export interface RestoreList {
  backups: BackupRow[];
  active: { loc: string; disk: string; mounted: boolean };
  running: boolean;
  last: { id: string; name: string; at: number; ended: number } | null;
  /** Versions that were replaced, or swapped back. */
  kept?: Kept[];
}

/** A version that is kept: a site folder, databases, or both. */
export interface Kept {
  id: string;
  name: string;
  at: number;
  /** before = what was in use before the restore; backup = the restored version, after it was swapped back. */
  what: "before" | "backup";
  backup: string;
  /** The restore that made it was cut off, so what is in use now may be incomplete. */
  stopped: boolean;
  kb: number;
  folder: boolean;
  /** ok = its dump is still there. */
  dbs: { name: string; label: string; ok: boolean }[];
}

export type StepStatus = "ok" | "skip" | "todo" | "fail";
export interface ItemResult {
  status?: "wait" | "run" | "ok" | "todo" | "fail";
  step?: string;
  steps?: Record<string, StepStatus>;
  notes?: (string | { step: string; text: string })[];
  error?: string;
  fix?: string;
}

interface Item {
  id: string;
  name: string;
  /** Why it cannot be restored; empty = it can. */
  blocked: string;
  done: boolean;
  /** Already on this Mac: choosing it replaces what is there, and that is never chosen for the user. */
  exists?: boolean;
  result: ItemResult;
}
export interface Need { what: string; ok: boolean; must: boolean; fix: string; page: "php" | "apps" }
export interface PlanSite extends Item {
  kind: "php" | "static" | "proxy" | "apache" | "folder";
  enabled: boolean;
  folder: string | null;
  php: string | null;
  size: number;
  steps: string[];
  envs: string[];
  dbs: string[];
  db_missing?: string;
  app: boolean;
  needs: Need[];
}
export interface PlanDb extends Item {
  engine: string;
  label: string;
  size: number;
  tables: number;
  sites: string[];
  how: "env" | "wp" | "chosen" | "unknown";
  /** A site with a similar name: only a suggestion, never chosen for the user. */
  hint: string | null;
  engine_up: boolean;
}
export interface PlanTask extends Item {
  kind: "worker" | "job";
  cmd: string;
  schedule: string;
  on: boolean;
}
export interface Plan {
  unchecked?: boolean;
  id: string;
  name: string;
  checked: number;
  secrets: boolean;
  unlocked: boolean;
  missing: string[];
  old_tld: string;
  tld: string;
  same_home: boolean;
  free: number;
  running: boolean;
  run: { at: number; ended: number; sites: string[]; dbs: string[]; tasks: string[] } | null;
  sites: PlanSite[];
  databases: PlanDb[];
  tasks: PlanTask[];
}

export interface Choice {
  sites: string[];
  dbs: string[];
  tasks: string[];
  /** Database -> site pairs chosen by the user; "" = the database only, without a site. */
  pairs: Record<string, string>;
  build: boolean;
}

export const rowId = (r: Pick<BackupRow, "loc" | "name">): string => `${r.loc}|${r.name}`;

/** The time of a backup is read from its name (20261223-023000): the folder date changes when the backup is copied to another disk. */
export function backupTime(name: string): number {
  const m = /^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)$/.exec(name);
  return m ? Math.floor(new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]).getTime() / 1000) : 0;
}

/** The key line from the pasted text. A single-line field joins the content of the key file, so the key is searched for, not split off by line. */
export function extractKey(text: string): string {
  const keys = text.match(/AGE-SECRET-KEY-(?:PQ-)?1[0-9A-Z]+/g);
  return keys ? keys.join("\n") : text.trim();
}

const open = (r: Item): boolean => !r.blocked && !r.done && !r.exists;

/** Initial choice: everything that is not on this Mac yet and can be restored. */
export function initialChoice(p: Plan): Choice {
  const ids = (rows: Item[]) => rows.filter(open).map((r) => r.id);
  return { sites: ids(p.sites), dbs: ids(p.databases), tasks: ids(p.tasks), pairs: {}, build: true };
}

/** Drops choices that can no longer be restored (finished or blocked) after the plan was reloaded. */
export function prune(c: Choice, p: Plan): Choice {
  const keep = (ids: string[], rows: Item[]) => ids.filter((i) => rows.some((r) => r.id === i && (open(r) || r.exists)));
  return { ...c, sites: keep(c.sites, p.sites), dbs: keep(c.dbs, p.databases), tasks: keep(c.tasks, p.tasks) };
}

/** Selected databases for which it is not clear yet which site they belong to; must be answered before restoring. */
export const unpaired = (p: Plan, c: Choice): PlanDb[] => p.databases.filter((d) => c.dbs.includes(d.id) && d.how === "unknown" && !(d.id in c.pairs));

/** Tools for packages and build that are not installed yet, when that step is selected. */
export function missingTools(p: Plan, c: Choice): { site: string; need: Need }[] {
  if (!c.build) return [];
  return p.sites.filter((s) => c.sites.includes(s.id)).flatMap((s) => s.needs.filter((n) => !n.ok).map((need) => ({ site: s.name, need })));
}

/** Selected sites that have a package or build step (both run project code). */
export const buildSites = (p: Plan, c: Choice): PlanSite[] => p.sites.filter((s) => c.sites.includes(s.id) && s.steps.length > 0);

/** Chosen sites and databases that are already on this Mac. */
export const replacing = (p: Plan, c: Choice): { sites: PlanSite[]; dbs: PlanDb[] } => ({
  sites: p.sites.filter((s) => s.exists && c.sites.includes(s.id)),
  dbs: p.databases.filter((d) => d.exists && c.dbs.includes(d.id)),
});

export const countChoice = (c: Choice): number => c.sites.length + c.dbs.length + c.tasks.length;

/** Body of POST /api/restore/run. Only the pairs of databases that are being restored. */
export function runBody(row: BackupRow, p: Plan, c: Choice, key: string, lang: string) {
  const r = replacing(p, c);
  const pairs = Object.fromEntries(Object.entries(c.pairs).filter(([db]) => c.dbs.includes(db)));
  return { loc: row.loc, name: row.name, lang, key: extractKey(key), sites: c.sites, dbs: c.dbs, tasks: c.tasks, pairs, build: c.build, replace: [...r.sites, ...r.dbs].map((x) => x.id) };
}

export interface Outcome { kind: "site" | "db" | "task"; id: string; name: string; result: ItemResult }

/** Results of the last run, failures first, then what needs action. */
export function outcomes(p: Plan): Outcome[] {
  if (!p.run) return [];
  const pick = (kind: Outcome["kind"], ids: string[], rows: Item[]) => rows.filter((r) => ids.includes(r.id)).map((r) => ({ kind, id: r.id, name: r.name, result: r.result }));
  const all = [...pick("site", p.run.sites, p.sites), ...pick("db", p.run.dbs, p.databases), ...pick("task", p.run.tasks, p.tasks)];
  const rank = (o: Outcome) => (o.result.status === "fail" ? 0 : o.result.status === "todo" ? 1 : 2);
  return p.running ? all : all.sort((a, b) => rank(a) - rank(b));
}

export type Verdict = "ok" | "todo" | "partial" | "fail";
export function verdict(rows: Outcome[]): Verdict {
  const bad = rows.filter((r) => r.result.status !== "ok" && r.result.status !== "todo").length;
  if (rows.length > 0 && bad === rows.length) return "fail";
  if (bad > 0) return "partial";
  return rows.some((r) => r.result.status === "todo") ? "todo" : "ok";
}

export const noteText = (n: string | { step: string; text: string }): string => (typeof n === "string" ? n : n.text);
