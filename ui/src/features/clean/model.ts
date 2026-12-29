// Model of the disk and memory analysis: types, grouping, estimates, and summaries of job results. The CLI decides the safety tier; the UI only shows it.
import { fmtBytes } from "../../lib";
import { t } from "../../i18n";
import type { JobStatus } from "../../jobs";
import { cleanLabel } from "../../serverText";

export type Tier = "safe" | "careful" | "show" | "detected";
export type DetectedClass = "aman" | "tinjau" | "terkunci";

export interface ScanRow {
  id: string;
  label: string;
  tier: Tier;
  bytes: number;
  complete: boolean;
  why: string;
  cost: string;
  paths: string[];
  items?: string[];
  age_days?: number | null;
  /** Only for the tier "detected" (app caches found automatically). */
  cls?: DetectedClass;
  src?: "apple" | "app" | "lainnya";
  orphan?: boolean;
  running?: boolean;
  loc?: string;
  /** Names of related processes that are running; the panel skips this row until they are closed. */
  busy?: string[];
  /** A snapshot from the analysis; the UI uses the live protection list (GET /api/clean/whitelist), not this. */
  protected?: boolean;
}

export interface Scan {
  at: number;
  rows: ScanRow[];
  safe_bytes: number;
  careful_bytes: number;
  detected_bytes?: number;
  disk_free: number;
  /** Set when the protection list is broken/unreadable: cleanup is stopped until it is repaired. */
  whitelist_error?: string;
}

export interface RunItem {
  id: string;
  label: string;
  tier: Tier;
  bytes: number;
  error: string | null;
}

export interface RunResult {
  dry_run: boolean;
  items: RunItem[];
  skipped: Skip[];
  bytes: number;
}

export interface Skip {
  id: string;
  reason: string;
  /** Stable code from the CLI; the Indonesian text in `reason` is only a fallback. */
  code?: string;
  args?: Record<string, string>;
}

/** Codes for skip reasons that have a translation (a test guards them against cli/labcli/clean.py). "refused" = the CLI text as it is. */
export const SKIP_CODES = ["bad_folder", "bad_id", "busy", "changed", "docker_down", "gone", "locked", "need_careful", "need_review", "not_folder", "not_in_catalog", "nolock", "procs", "protected", "recent", "running", "served", "show_only", "too_close", "agent_unknown", "agent_protected", "app_unknown", "app_protected", "app_cask", "app_root", "app_procs", "app_running"] as const;

export function skipReason(s: Skip): string {
  if (s.code && (SKIP_CODES as readonly string[]).includes(s.code)) return t(`system.cl.skip.${s.code}` as never, s.args);
  return s.reason;
}

export const skipList = (skipped: Skip[]) => skipped.map((s) => `${entryNames([s.id])[0]} (${skipReason(s)})`).join("; ");

/** Prefixes of ids that hold a fingerprint (hash) and so cannot be read: their kind and number are given instead. */
const HASHED = ["in", "ap", "pg", "la"] as const;

/** Human-readable names for entry ids. The history and the "skipped" list carry only the ids, not the labels. */
export function entryNames(ids: readonly string[]): string[] {
  const out: string[] = [];
  const count = new Map<string, number>();
  for (const id of ids) {
    const m = /^([a-z]{2}):(.+)$/.exec(id);
    const kind = m?.[1] ?? "";
    if ((HASHED as readonly string[]).includes(kind)) count.set(kind, (count.get(kind) ?? 0) + 1);
    else if (id === "op:saved-state") out.push(t("system.cl.op.saved"));
    else if (id === "op:ql-cache") out.push(t("system.cl.op.ql"));
    else if (id.startsWith("(")) out.push(t("system.cl.entry.bad"));
    else out.push(cleanLabel({ id, label: m ? m[2] : id }));
  }
  for (const k of HASHED) if (count.has(k)) out.push(t(`system.cl.entry.${k}`, { n: count.get(k)! }));
  return out;
}

/** Bytes of one tier without the protected rows (live protection list). */
export function tierBytes(scan: Scan | null, tier: Tier, wl: ReadonlySet<string>): number {
  return (scan?.rows ?? []).filter((r) => r.tier === tier && !wl.has(r.id)).reduce((a, r) => a + r.bytes, 0);
}

export interface HistoryEntry {
  at: number;
  ids: string[];
  bytes: number;
  items: { id: string; bytes: number; error: string }[];
  skipped: Skip[];
}

export interface History {
  runs: number;
  total_freed: number;
  entries: HistoryEntry[];
}

/** An answer with a wrong shape counts as unreadable (null), do not guess. */
export function parseHistory(v: unknown): History | null {
  const h = v as History | null;
  if (!h || !Array.isArray(h.entries) || !Number.isFinite(h.runs) || !Number.isFinite(h.total_freed)) return null;
  return h;
}

export function group(scan: Scan | null): Record<Tier, ScanRow[]> {
  const out: Record<Tier, ScanRow[]> = { safe: [], careful: [], show: [], detected: [] };
  const rows = scan?.rows ?? [];
  // The CLI gives the same answer for a Docker that is off and one that is not installed. The Docker managed by the panel runs through Colima; without its
  // folder Docker is really not installed, so the entries do not apply and must not tell anyone to start it.
  const noDocker = rows.some((r) => r.id === "colima-data" && r.complete && r.bytes === 0);
  for (const r of rows) if (!(noDocker && r.id.startsWith("docker-") && isUnread(r))) out[r.tier]?.push(r);
  return out;
}

/** Combined size of the selected rows. Ids that are not in the analysis (expired) are ignored. */
export function estimate(scan: Scan | null, ids: Iterable<string>): number {
  const by = new Map((scan?.rows ?? []).map((r) => [r.id, r]));
  let n = 0;
  for (const id of ids) {
    const r = by.get(id);
    if (r && r.tier !== "show" && !(r.tier === "detected" && r.cls === "terkunci")) n += r.bytes;
  }
  return n;
}

export function scanAge(at: number, now: number): string {
  const s = Math.max(0, now - at);
  if (s < 90) return t("system.cl.justNow");
  if (s < 3600) return t("fmt.ago", { span: t("fmt.min", { n: Math.round(s / 60) }) });
  if (s < 86400) return t("fmt.ago", { span: t("fmt.hour", { n: Math.round(s / 3600) }) });
  return t("fmt.ago", { span: t("fmt.day", { n: Math.round(s / 86400) }) });
}

/** An analysis result older than 1 day counts as stale: sizes may have changed. */
export const isStale = (at: number, now: number) => now - at > 86400;
/** An old result (> 6 hours): a small mark; only after a day comes the isStale warning. */
export const isOld = (at: number, now: number) => now - at > 6 * 3600;

export function ageLabel(days: number | null | undefined): string {
  if (days == null) return t("system.cl.noAge");
  if (days < 1) return t("system.cl.today");
  return t("fmt.ago", { span: t("fmt.day", { n: days }) });
}

/** Not readable at all (e.g. Docker is off, the Trash without permission): the size is unknown, not 0. */
export const isUnread = (r: Pick<ScanRow, "bytes" | "complete">) => !r.complete && r.bytes === 0;

/** Why an unreadable entry cannot be cleaned yet, and what to do about it. */
export const unreadWhy = (r: Pick<ScanRow, "id">): string => t(r.id.startsWith("docker-") ? "system.cl.unread.docker" : "system.cl.unread.why");

export function sizeLabel(r: Pick<ScanRow, "bytes" | "complete">): string {
  if (isUnread(r)) return t("system.cl.unread");
  return r.complete ? fmtBytes(r.bytes) : `≥ ${t("system.cl.partial", { size: fmtBytes(r.bytes) })}`;
}

/** Output of the `macpanel clean run` job: JSON on the last line. Null when it cannot be read (do not guess). */
export function parseRun(output: string): RunResult | null {
  const lines = output.trim().split("\n").filter(Boolean);
  for (let i = lines.length - 1; i >= 0; i--) {
    try {
      const v = JSON.parse(lines[i]);
      if (v && Array.isArray(v.items) && Array.isArray(v.skipped)) return v as RunResult;
    } catch {
      /* not JSON: try the line before */
    }
  }
  return null;
}

export function runSummary(r: RunResult | null): { tone: "ok" | "warn" | "bad"; text: string } {
  if (!r) return { tone: "warn", text: t("system.cl.runUnreadable") };
  const errs = r.items.filter((i) => i.error).length;
  const done = r.items.length - errs;
  if (done === 0 && r.skipped.length && !errs) {
    return { tone: "warn", text: t("system.cl.nothing", { n: r.skipped.length, reasons: r.skipped.map(skipReason).join("; ") }) };
  }
  // What was moved to the Trash has not freed space yet, and scheduled jobs have no size: neither may be written as "freed".
  const kind = r.items[0]?.id.slice(0, 3);
  const trashed = kind === "in:" || kind === "ap:";
  const parts: string[] = [];
  if (done > 0 || r.bytes > 0 || !errs) parts.push(kind === "la:" ? t("system.cl.agentsDone", { n: done }) : t(trashed ? "system.cl.trashed" : "system.cl.freed", { size: fmtBytes(r.bytes), n: done }));
  if (errs) parts.push(t("system.cl.failed", { n: errs }));
  if (r.skipped.length) parts.push(t("system.cl.skippedN", { n: r.skipped.length, reasons: r.skipped.map(skipReason).join("; ") }));
  return { tone: errs || r.skipped.length ? "warn" : "ok", text: `${parts.join(", ")}.${trashed && done > 0 ? ` ${t("system.cl.trashedNote")}` : ""}` };
}

/** The result of one cleanup job. A failed job prints no result, and that must not read as "Done". */
export function jobSummary(output: string, status: JobStatus): { tone: "ok" | "warn" | "bad"; text: string } {
  const r = parseRun(output);
  return !r && status !== "ok" ? { tone: "bad", text: t("system.cl.runFailed") } : runSummary(r);
}

// ---- memori

export interface MemGroup {
  label: string;
  mb: number;
  procs: number;
  pids: number[];
}

export interface MemSuggestion {
  id: string;
  label: string;
  action: "stop";
  mb: number | null;
  code?: "php_unused" | "optional";
}

export interface MemView {
  mem: { total_mb?: number; wired_mb?: number; active_mb?: number; inactive_mb?: number; compressed_mb?: number; free_mb?: number; swap_used_mb?: number; pressure_free_pct?: number };
  groups: MemGroup[];
  suggestions: MemSuggestion[];
  /** Missing in an old CLI: the swap card is hidden, not emptied. */
  swap?: MemSwap;
}

// ---- swap and who holds it (macpanel mem swap). The CLI classifies; the UI only shows it.

export type HolderKind = "service" | "app" | "system" | "daemon";

export interface SwapHolder {
  pid: number;
  pids?: number[];
  procs?: number;
  name: string;
  kind: HolderKind;
  /** Set when kind = service. */
  service?: string;
  label?: string;
  restart?: boolean;
  /** Compressed memory OR swap of the process (CMPRS from top); macOS does not separate the two without root. */
  cmprs_mb: number;
  mem_mb: number | null;
}

export interface MemSwap {
  used_mb: number | null;
  total_mb: number | null;
  level: "normal" | "warn" | "critical" | null;
  free_pct: number | null;
  holders: SwapHolder[];
  holders_ok: boolean;
  min_mb: number;
}

/** The same as the alert threshold in Go (hardware.SwapHoldMB / SwapHoldPressMax). */
export const SWAP_HOLD_MB = 1024;
export const SWAP_HOLD_FREE_PCT = 50;

/** Leftover swap: much in use although there is plenty of RAM. It slows nothing down; it is freed when its owner is closed/restarted. */
export function swapLeftover(s: MemSwap): boolean {
  if (s.level && s.level !== "normal") return false; // macOS itself says that memory is under pressure: do not call it plenty
  return s.used_mb != null && s.free_pct != null && s.used_mb > SWAP_HOLD_MB && s.free_pct > SWAP_HOLD_FREE_PCT;
}

export const HOLDER_KINDS: readonly HolderKind[] = ["service", "app", "system", "daemon"];

/** An answer with an unknown shape (another version) is dropped, not guessed at. */
export function validSwap(v: unknown): MemSwap | null {
  const s = v as MemSwap | null;
  if (!s || typeof s !== "object" || !Array.isArray(s.holders)) return null;
  return { ...s, holders: s.holders.filter((h) => h && Number.isFinite(h.cmprs_mb) && typeof h.name === "string" && HOLDER_KINDS.includes(h.kind)) };
}

/** Effect of a restart per service, for the text of the confirmation dialog. */
export function restartEffectKey(id: string): "system.swap.fx.docker" | "system.swap.fx.deps" | "system.swap.fx.brief" {
  if (id === "docker") return "system.swap.fx.docker";
  if (/^(mysql|mariadb|postgresql|redis|nginx|php-[0-9.]+)$/.test(id)) return "system.swap.fx.deps";
  return "system.swap.fx.brief";
}

export type MemLevel = "ok" | "warn" | "bad";

/** One verdict for the whole tab: the pressure level from macOS, or (old CLI) the free percentage with guideline thresholds. Null = unreadable. */
export function memLevel(d: Pick<MemView, "mem" | "swap">): MemLevel | null {
  const lv = d.swap?.level;
  if (lv) return lv === "normal" ? "ok" : lv === "warn" ? "warn" : "bad";
  const pct = d.mem.pressure_free_pct;
  if (pct == null) return null;
  return pct >= 40 ? "ok" : pct >= 20 ? "warn" : "bad";
}

/** Reason for a suggestion, from the CLI code. An old CLI sends no code: it is derived from the id, so Indonesian text does not leak into English mode. */
export const suggestionText = (s: MemSuggestion): string => t((s.code ?? (s.id.startsWith("php-") ? "php_unused" : "optional")) === "php_unused" ? "system.mem.sg.php" : "system.mem.sg.opt");

/** Name of a process group from the CLI; only two are not product names. */
export const groupName = (label: string): string => (label === "Peramban" ? t("system.mem.grp.browser") : label === "PHP (CLI/tes)" ? t("system.mem.grp.phpcli") : label);

/** The part used by apps (not cache): wired + active + compressed. inactive is cache that macOS can release at any time. */
export function appUsedMb(m: MemView["mem"]): number | null {
  if (m.wired_mb == null || m.active_mb == null || m.compressed_mb == null) return null;
  return m.wired_mb + m.active_mb + m.compressed_mb;
}

// ---- detected caches

/** Threshold of the initial view: smaller ones are hidden (a switch shows them). Sizes in base 1000, like macOS. */
export const SMALL_BYTES = 50 * 1000 * 1000;

/** Translation key for why a row was detected. Derived from the class, not from the server text, so that it follows the UI language. */
export function whyKey(r: ScanRow): string {
  if (r.cls === "terkunci") {
    return r.src === "apple" ? "apple" : r.running ? "running" : "unreadable";
  }
  return r.cls === "aman" ? "orphan" : "review";
}

export const isBusy = (r: ScanRow) => (r.busy?.length ?? 0) > 0;
export const canPick = (r: ScanRow) => r.tier === "detected" && r.cls !== "terkunci" && !isBusy(r);

export const DETECTED_FACETS: { id: string; test: (r: ScanRow) => boolean }[] = [
  { id: "aman", test: (r) => r.cls === "aman" },
  { id: "tinjau", test: (r) => r.cls === "tinjau" },
  { id: "terkunci", test: (r) => r.cls === "terkunci" },
  { id: "yatim", test: (r) => !!r.orphan },
  { id: "apple", test: (r) => r.src === "apple" },
];

/** Ids that may be sent from a filter result: never contains Locked rows. */
export function pickableIds(rows: readonly ScanRow[]): string[] {
  return rows.filter(canPick).map((r) => r.id);
}

export function sumBytes(rows: readonly ScanRow[], ids: Iterable<string>): number {
  const by = new Map(rows.map((r) => [r.id, r]));
  let n = 0;
  for (const id of ids) {
    const r = by.get(id);
    if (r && canPick(r)) n += r.bytes;
  }
  return n;
}

export interface Installer {
  id: string;
  name: string;
  where: string;
  bytes: number;
  age_days: number;
}

export interface Installers {
  rows: Installer[];
  total: number;
  unreadable: string[];
  truncated: boolean;
}

/** An answer with a wrong shape counts as unreadable (null), do not guess. */
export function parseInstallers(v: unknown): Installers | null {
  const d = v as Installers | null;
  if (!d || !Array.isArray(d.rows) || !Array.isArray(d.unreadable)) return null;
  if (!d.rows.every((r) => r && typeof r.id === "string" && typeof r.name === "string" && Number.isFinite(r.bytes) && Number.isFinite(r.age_days))) return null;
  return d;
}

/** The threshold for "old" in the quick select button. */
export const OLD_DAYS = 30;

export const olderThan = (rows: readonly Installer[], days: number) => rows.filter((r) => r.age_days >= days).map((r) => r.id);

export const installerBytes = (rows: readonly Installer[], ids: Iterable<string>) => {
  const by = new Map(rows.map((r) => [r.id, r.bytes]));
  let n = 0;
  for (const id of ids) n += by.get(id) ?? 0;
  return n;
};

export interface LargeFile {
  path: string;
  bytes: number;
  age_days: number;
}

export interface LargeScan {
  at: number;
  rows: LargeFile[];
  total: number;
  dirs: number;
  unreadable: string[];
  complete: boolean;
  truncated: boolean;
}

/** A wrong shape gives null. The caller tells "never scanned" (the server answers `null`) from "unreadable" (wrong shape). */
export function parseLarge(v: unknown): LargeScan | null {
  const d = v as LargeScan | null;
  if (!d || !Array.isArray(d.rows) || !Array.isArray(d.unreadable) || typeof d.complete !== "boolean" || ![d.at, d.total, d.dirs].every(Number.isFinite)) return null;
  return d.rows.every((r) => r && typeof r.path === "string" && Number.isFinite(r.bytes) && Number.isFinite(r.age_days)) ? d : null;
}

/** The secret filter of the server replaces long sequences with this marker; a path that contains it must not be copied. */
export const MASK = "[disamarkan]";
export const isMasked = (path: string) => path.includes(MASK);

export type PurgeState = "ok" | "served" | "running" | "procs" | "nolock" | "recent";

export interface PurgeRow {
  id: string;
  project: string;
  kind: "node" | "php";
  bytes: number;
  idle_days: number;
  state: PurgeState;
}

export interface PurgeScan {
  at: number;
  rows: PurgeRow[];
  total: number;
  ok_total: number;
  dirs: number;
  unreadable: string[];
  complete: boolean;
  truncated: boolean;
  procs_ok: boolean;
  nginx_ok: boolean;
  days: number;
}

const PURGE_STATES: readonly string[] = ["ok", "served", "running", "procs", "nolock", "recent"];

/** A wrong shape gives null; the caller tells "never searched" (null from the server) from "unreadable". */
export function parsePurge(v: unknown): PurgeScan | null {
  const d = v as PurgeScan | null;
  if (!d || !Array.isArray(d.rows) || !Array.isArray(d.unreadable)) return null;
  if (typeof d.complete !== "boolean" || typeof d.procs_ok !== "boolean" || typeof d.nginx_ok !== "boolean") return null;
  if (![d.at, d.total, d.ok_total, d.dirs, d.days].every(Number.isFinite)) return null;
  const ok = d.rows.every(
    (r) => r && typeof r.id === "string" && typeof r.project === "string" && (r.kind === "node" || r.kind === "php") && Number.isFinite(r.bytes) && Number.isFinite(r.idle_days) && PURGE_STATES.includes(r.state),
  );
  return ok ? d : null;
}

/** Ids of the rows that may be removed (status ok only). The only gate to the selection: other rows never get in. */
export const purgeable = (rows: readonly PurgeRow[]): string[] => rows.filter((r) => r.state === "ok").map((r) => r.id);

export const purgeBytes = (rows: readonly PurgeRow[], ids: readonly string[]): number => rows.filter((r) => r.state === "ok" && ids.includes(r.id)).reduce((a, r) => a + r.bytes, 0);

export type AgentState = "orphan" | "unknown" | "protected";

export interface AgentRow {
  id: string;
  label: string;
  file: string;
  program: string;
  state: AgentState;
}

export interface AgentScan {
  at: number;
  rows: AgentRow[];
  total: number;
  unreadable: boolean;
}

export interface OptTask {
  id: "op:saved-state" | "op:ql-cache";
  bytes: number;
  count: number;
  skipped: number;
  procs_ok: boolean;
  days: number;
}

export interface OptView {
  agents: AgentScan;
  tasks: OptTask[];
}

const AGENT_STATES: readonly string[] = ["orphan", "unknown", "protected"];
const OPT_IDS: readonly string[] = ["op:saved-state", "op:ql-cache"];

/** A wrong shape gives null (unreadable), not a guess. */
export function parseOptimize(v: unknown): OptView | null {
  const d = v as { agents?: AgentScan; optimize?: { tasks?: OptTask[] } } | null;
  const a = d?.agents;
  const t = d?.optimize?.tasks;
  if (!a || !Array.isArray(a.rows) || typeof a.unreadable !== "boolean" || ![a.at, a.total].every(Number.isFinite) || !Array.isArray(t)) return null;
  const rowsOk = a.rows.every((r) => r && typeof r.id === "string" && typeof r.label === "string" && typeof r.file === "string" && typeof r.program === "string" && AGENT_STATES.includes(r.state));
  const tasksOk = t.every((x) => x && OPT_IDS.includes(x.id) && [x.bytes, x.count, x.skipped, x.days].every(Number.isFinite) && typeof x.procs_ok === "boolean");
  return rowsOk && tasksOk ? { agents: a, tasks: t } : null;
}

/** Only orphaned schedules may be disabled/removed. */
export const orphanIds = (rows: readonly AgentRow[]): string[] => rows.filter((r) => r.state === "orphan").map((r) => r.id);
/** Tasks that have something to do (saved-state: there are candidates; ql-cache: always allowed when there is a cache). */
export const taskRunnable = (x: OptTask): boolean => x.count > 0;

/** `cask`: installed with Homebrew, so it can only be removed in System › Packages. */
export type AppState = "ok" | "root" | "protected" | "unknown" | "procs" | "running" | "cask";
export const MAX_APP_PICK = 10;

export interface AppLeftover {
  kind: string;
  path: string;
  bytes: number;
  readable: boolean;
  action: "trash" | "keep";
}

export interface AppRow {
  id: string;
  name: string;
  version: string;
  bundle_id: string;
  path: string;
  bytes: number;
  complete: boolean;
  state: AppState;
  leftovers: AppLeftover[];
  trash_bytes: number;
}

export interface AppsScan {
  at: number;
  rows: AppRow[];
  total: number;
  procs_ok: boolean;
}

const APP_STATES: readonly string[] = ["ok", "root", "protected", "unknown", "procs", "running", "cask"];

/** A wrong shape gives null (unreadable), not a guess. */
export function parseApps(v: unknown): AppsScan | null {
  const d = v as AppsScan | null;
  if (!d || !Array.isArray(d.rows) || typeof d.procs_ok !== "boolean" || ![d.at, d.total].every(Number.isFinite)) return null;
  const ok = d.rows.every(
    (r) =>
      r &&
      typeof r.id === "string" &&
      typeof r.name === "string" &&
      typeof r.path === "string" &&
      typeof r.version === "string" &&
      APP_STATES.includes(r.state) &&
      Number.isFinite(r.bytes) &&
      Number.isFinite(r.trash_bytes) &&
      Array.isArray(r.leftovers) &&
      r.leftovers.every((l) => l && typeof l.kind === "string" && typeof l.path === "string" && Number.isFinite(l.bytes) && (l.action === "trash" || l.action === "keep")),
  );
  return ok ? d : null;
}

/** Ids of the apps that may be selected (status ok only). */
export const removableApps = (rows: readonly AppRow[]): string[] => rows.filter((r) => r.state === "ok").map((r) => r.id);
/** Space that moves to the Trash: the app + safe leftovers, only for eligible rows. */
export const appBytes = (rows: readonly AppRow[], ids: readonly string[]): number => rows.filter((r) => r.state === "ok" && ids.includes(r.id)).reduce((a, r) => a + r.bytes + r.trash_bytes, 0);

