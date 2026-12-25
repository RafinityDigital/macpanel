// Model of the service exposure: types, status labels, and sorting. The server decides what "needs attention" (status); the block state is read from the
// firewall rules in force.
import type { Tone } from "../../ui";
import { t } from "../../i18n";
import { blockState, helperReady, protectedReason, type FwStatus } from "../firewall/model";

export type Scope = "loopback" | "tailnet" | "all" | "lan";
export type Status = "loopback" | "tailnet" | "system" | "guarded" | "blocked" | "unknown" | "allowed" | "flagged";

export interface ExItem {
  key: string;
  proc: string;
  pid: number | null;
  port: number;
  bind: string;
  scope: Scope;
  system: boolean;
  lan_reachable: boolean | null;
  pf_guarded?: boolean;
  service: string;
  hidden: boolean;
  status: Status;
}

export interface ExView {
  now: { at: number; lan_ip: string | null; errors: string[] } | null;
  stale: boolean;
  items: ExItem[];
  allowed: string[];
  defaults: string[];
  findings: number;
  confirm_samples: number;
  interval: number;
  can_edit: boolean;
}

/** Status in the table: the server status plus two states of a block rule that only the firewall knows. */
export type RowStatus = Status | "off" | "unproven";

const TONES: Record<RowStatus, Tone> = { flagged: "bad", off: "bad", unproven: "warn", unknown: "warn", allowed: "ok", guarded: "ok", blocked: "ok", system: "mute", tailnet: "ok", loopback: "ok" };
const ORDER: Record<RowStatus, number> = { off: 0, flagged: 0, unproven: 1, unknown: 1, allowed: 2, guarded: 3, blocked: 4, system: 5, tailnet: 6, loopback: 7 };

/** Status text that says what it means, not only a color. */
export const statusInfo = (s: RowStatus): { label: string; tone: Tone; hint: string } => ({ label: t(`system.ex.st.${s}`), tone: TONES[s], hint: t(`system.ex.st.${s}.hint`) });

/**
 * Status of one service. The server check runs every 5 minutes and only knows WRITTEN rules, so a block is judged from `fw`: a rule that was just added or
 * removed shows at once, and a rule that is not in force is not called "Blocked".
 */
export function rowStatus(i: ExItem, allowed: readonly string[], fw: FwStatus | null): RowStatus {
  if (i.status === "loopback" || i.status === "tailnet") return i.status;
  const b = blockState(i.port, i.pf_guarded === true || i.status === "guarded", fw);
  if (b === "blocked") return "guarded";
  if (b !== "none") return b;
  if (i.status !== "guarded") return i.status;
  // The rule is gone since the last check: judge again, the way the server judges a service without a rule.
  if (i.system) return "system";
  if (i.lan_reachable === null) return "unknown";
  if (!i.lan_reachable) return "blocked";
  return allowed.includes(i.key) ? "allowed" : "flagged";
}

export interface ExRow {
  item: ExItem;
  status: RowStatus;
  /** The addresses it listens on; IPv4 and IPv6 of the same service become one row. */
  binds: string[];
}

/** Table rows: one per service and port, those that need attention first, without those that can only be opened from this Mac. */
export function exRows(v: Pick<ExView, "items" | "allowed">, fw: FwStatus | null): ExRow[] {
  const by = new Map<string, ExRow>();
  for (const item of v.items) {
    const status = rowStatus(item, v.allowed, fw);
    if (status === "loopback") continue;
    const old = by.get(item.key);
    if (!old) {
      by.set(item.key, { item, status, binds: [item.bind] });
      continue;
    }
    if (!old.binds.includes(item.bind)) old.binds.push(item.bind);
    if (ORDER[status] < ORDER[old.status]) {
      old.item = item;
      old.status = status;
    }
  }
  return [...by.values()].sort((a, b) => ORDER[a.status] - ORDER[b.status] || a.item.port - b.item.port || a.item.proc.localeCompare(b.item.proc));
}

/** Services that can only be opened from this Mac, as "name port"; IPv4 and IPv6 are merged. */
export const localServices = (items: readonly ExItem[]): string[] => [...new Set(items.filter((i) => i.status === "loopback").sort((a, b) => a.port - b.port).map((i) => `${i.proc} ${i.port}`))];

/** Human-readable name: the process, or the service recognized by its port number when the process belongs to the system. */
export function displayName(i: Pick<ExItem, "proc" | "hidden" | "service" | "port">): string {
  if (!i.hidden) return i.proc;
  if (i.port === 22) return "SSH";
  if (i.port === 5900) return t("system.ex.screen");
  return i.service ? t("system.ex.hiddenSvc", { service: i.service }) : t("system.ex.hidden");
}

/** The summary sentence above the table. `bad`: there is something to look at, or the result cannot be relied on. */
export function summary(v: Pick<ExView, "now" | "stale">, rows: readonly ExRow[]): { text: string; bad: boolean } {
  if (!v.now) return { text: t("system.ex.sum.none"), bad: false };
  const count = (s: RowStatus) => rows.filter((r) => r.status === s).length;
  const flagged = count("flagged") > 0 ? t("system.ex.sum.flagged", { n: count("flagged") }) : "";
  if (count("off") > 0) return { text: [t("system.ex.sum.off", { n: count("off") }), flagged].filter(Boolean).join(" "), bad: true };
  if (v.stale) return { text: t("system.ex.sum.stale"), bad: true };
  if (flagged) return { text: flagged, bad: true };
  if (v.now.lan_ip === null) return { text: t("system.ex.sum.noip"), bad: true };
  return { text: t("system.ex.sum.ok"), bad: false };
}

export const isDefaultEntry = (e: string, defaults: readonly string[]): boolean => defaults.includes(e);

/** An entry "process:port" in the list marked as intended, written with the same name as in the table ("?" = a process of the system). */
export function entryName(entry: string): string {
  const i = entry.lastIndexOf(":");
  const proc = entry.slice(0, i);
  const port = Number(entry.slice(i + 1));
  return t("system.ex.srPort", { name: displayName({ proc, hidden: proc === "?", service: "", port }), port });
}

/**
 * Is SSH on? The check always tries port 22 on the home network address, and that port cannot be blocked from the panel, so when it is not in the list, Remote
 * Login is off. Null = not checked yet, checked too long ago, or the address could not be read.
 */
export function sshOn(v: Pick<ExView, "now" | "stale" | "items"> | null): boolean | null {
  if (!v?.now || v.stale || v.now.lan_ip === null) return null;
  return v.items.some((i) => i.port === 22);
}

/** A row with a Block button: possibly reachable, and its port is not protected. The button stays (disabled) while the firewall is not ready. */
export function blockable(r: ExRow, fw: FwStatus | null): boolean {
  if (!fw) return false;
  return ["flagged", "allowed", "unknown", "system"].includes(r.status) && protectedReason(r.item.port, "tailnet", fw) === "";
}

/** Why the Block button is disabled, or "" when it is ready to use. */
export function blockOff(fw: FwStatus | null): "" | "helper" | "pf" {
  if (!fw || !helperReady(fw)) return "helper";
  return fw.helper.pf_enabled === false ? "pf" : "";
}

/** Can be blocked right now from its row. */
export const canBlock = (r: ExRow, fw: FwStatus | null): boolean => blockOff(fw) === "" && blockable(r, fw);
