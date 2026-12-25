// Pure model (without React) for the firewall part of System > "Firewall & ports". Tested in model.test.ts.

export type FwMode = "tailnet" | "none";

export interface FwStatus {
  helper: {
    installed: boolean;
    reachable: boolean;
    version: number | null;
    outdated: boolean;
    pf_enabled: boolean | null;
    active: number[];
    pending: { until: number } | null;
    error: string;
  };
  rustdesk_legacy: boolean;
  ports: { port: number; mode: FwMode }[];
  port_tertulis_diblokir: number[];
  install_cmd: string;
  protected_any: number[];
  protected_none: number[];
  max_revert: number;
}

/** Automatic revert for a total block (it can lock you out); a block from the LAN does not lock out the tailnet. */
export const REVERT_FOR_TOTAL = 60;

export type RuleState = "active" | "pending" | "down";

/** A rule is "active" only when the root helper proves it in the kernel; being written down is not enough. */
export function ruleState(port: number, helperUp: boolean, active: readonly number[]): RuleState {
  if (!helperUp) return "pending";
  return active.includes(port) ? "active" : "down";
}

/**
 * Block state of one port according to the rules that are really loaded, not according to the file.
 * "off" = the rule is written but not in effect (the port is still open); "unproven" = written, but the helper cannot be asked.
 */
export type BlockState = "none" | "blocked" | "off" | "unproven";

export function blockState(port: number, sampled: boolean, fw: Pick<FwStatus, "helper" | "ports" | "port_tertulis_diblokir"> | null): BlockState {
  if (!fw) return sampled ? "unproven" : "none"; // `sampled`: result of the 5-minute check, used only while there is no firewall status yet
  const listed = fw.ports.some((r) => r.port === port);
  const written = listed || fw.port_tertulis_diblokir.includes(port);
  if (!fw.helper.reachable) return written ? "unproven" : "none";
  if (fw.helper.active.includes(port)) return fw.helper.pf_enabled === false ? "off" : "blocked";
  if (listed) return "off";
  return written ? "unproven" : "none"; // the old RustDesk lock: a separate anchor that the helper does not read
}

export function parsePort(s: string): number | null {
  const v = s.trim();
  if (!/^[0-9]{1,5}$/.test(v)) return null;
  const n = Number(v);
  return n >= 1 && n <= 65535 ? n : null;
}

/** Why the port may not be used with that mode, or "" when it may. The helper still has the final say. */
export function protectedReason(port: number, mode: FwMode, fw: Pick<FwStatus, "protected_any" | "protected_none">): "any" | "none" | "" {
  if (fw.protected_any.includes(port)) return "any";
  if (mode === "none" && fw.protected_none.includes(port)) return "none";
  return "";
}

export function secondsLeft(until: number, nowMs: number): number {
  return Math.max(0, Math.ceil(until - nowMs / 1000));
}

/** The helper is ready for use from the panel: installed, answering, and of a matching version. */
export function helperReady(fw: Pick<FwStatus, "helper">): boolean {
  return fw.helper.reachable && !fw.helper.outdated;
}

export function revertFor(mode: FwMode): number {
  return mode === "none" ? REVERT_FOR_TOTAL : 0;
}
