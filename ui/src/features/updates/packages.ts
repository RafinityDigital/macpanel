/** Known holes in the packages of projects: shapes of GET /api/pkgs/audit and what the page says about them. */
export type Severity = "critical" | "high" | "medium" | "low" | "";
export interface PkgTo { version: string; above: boolean }
export interface PkgHole { severity: Severity; title: string; cve: string; link: string }
export interface PkgRow { name: string; version: string; dev: boolean; severity: Severity; n: number; to: { all: PkgTo | null; near: PkgTo | null; closes: number }; fix: "version" | "yes" | "major" | "none" | "unknown"; holes: PkgHole[] }
export interface PkgCheck { tool: "composer" | "npm" | "pnpm"; at: number; rows: PkgRow[]; error: string; private?: number }
export interface PkgProject { path: string; checks: PkgCheck[]; muted: boolean }
export interface PkgAudit { at: number; auto: boolean; projects: PkgProject[]; roots: string[] }

type Say = (key: string, vars?: Record<string, string | number>) => string;

/** Packages that go to the server; the rest is only used while developing. */
export const live = (rows: readonly PkgRow[]): PkgRow[] => rows.filter((r) => !r.dev);
const allRows = (p: PkgProject): PkgRow[] => p.checks.flatMap((c) => c.rows);
const count = (rows: readonly PkgRow[], s: Severity): number => rows.filter((r) => r.severity === s).length;
export const criticalLive = (p: PkgProject): number => count(live(allRows(p)), "critical");
export const isClean = (p: PkgProject): boolean => p.checks.every((c) => c.rows.length === 0 && !c.error && !c.private);

/** What to look at first: critical holes that go to the server, then high ones, then the number of packages. */
export function worstFirst(a: PkgProject, b: PkgProject): number {
  const [x, y] = [live(allRows(a)), live(allRows(b))];
  return Number(a.muted) - Number(b.muted) || count(y, "critical") - count(x, "critical") || count(y, "high") - count(x, "high") || y.length - x.length || allRows(b).length - allRows(a).length || a.path.localeCompare(b.path);
}

/** One line for a closed project. */
export function summary(p: PkgProject, t: Say): string {
  const rows = live(allRows(p));
  if (rows.length === 0) {
    if (allRows(p).length) return t("ops.vuln.onlyDev");
    return t(p.checks.some((c) => c.error) ? "ops.vuln.failed" : "ops.vuln.partly");
  }
  const critical = count(rows, "critical");
  const high = count(rows, "high");
  const rest = rows.length - critical - high;
  return [critical && t("ops.vuln.n.critical", { n: critical }), high && t("ops.vuln.n.high", { n: high }), rest && t("ops.vuln.n.rest", { n: rest })].filter(Boolean).join(", ");
}

export const severityKey = (s: Severity): string => `ops.vuln.sev.${s || "unknown"}`;

export function fixText(r: PkgRow, t: Say): string {
  if (r.fix !== "version") return t(`ops.vuln.fix.${r.fix}`);
  const say = (v: PkgTo) => (v.above ? t("ops.vuln.above", { v: v.version }) : v.version);
  const { all, near, closes } = r.to;
  if (near && all) return t("ops.vuln.fix.near", { near: say(near), closes, n: r.n, all: say(all) });
  if (near) return t("ops.vuln.fix.part", { near: say(near), closes, n: r.n });
  return all ? t("ops.vuln.fix.all", { all: say(all) }) : t("ops.vuln.fix.none");
}

/** The command that raises what the project itself allows, and the file that sets those limits. */
export const COMMANDS: Record<PkgCheck["tool"], { cmd: string; file: string }> = {
  composer: { cmd: "composer update", file: "composer.json" },
  npm: { cmd: "npm audit fix", file: "package.json" },
  pnpm: { cmd: "pnpm update", file: "package.json" },
};
export const fixable = (c: PkgCheck): boolean => c.rows.some((r) => r.fix === "version" || r.fix === "yes");
