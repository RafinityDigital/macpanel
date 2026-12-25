import type { AlertItem } from "../../data";

export interface HeroSvc { installed: boolean; optional: boolean; off?: boolean; state: string; label: string }

/** Health summary of the services for the Overview heading. "all" only when ALL installed services are running (the heading and the count must not contradict
 *  each other). Off on purpose is no problem: "core" when only optional services are off, "chosen" when Stop turned off a core service as well. Without
 *  installed services ("none") nothing can be called running. */
export function heroOf<T extends HeroSvc>(services: T[]) {
  const installed = services.filter((s) => s.installed);
  const down = installed.filter((s) => s.state !== "running");
  const bad = down.filter((s) => !s.optional && !s.off);
  const off = down.filter((s) => s.optional || s.off);
  const kind: "none" | "bad" | "chosen" | "core" | "all" = !installed.length ? "none" : bad.length ? "bad" : off.some((s) => !s.optional) ? "chosen" : off.length ? "core" : "all";
  return { kind, bad, off, running: installed.length - down.length, total: installed.length };
}

/**
 * How many important problems the heading counts: services that are down plus unread important alerts. Smaller alerts are only in the bell.
 * "Service down" alerts are skipped because the list of services is fresher (30 seconds) than the list of alerts (60 seconds).
 */
export const importantOf = (bad: unknown[], alerts: AlertItem[]) => bad.length + alerts.filter((a) => !a.read && a.level === "bad" && a.code !== "svc.down").length;

/** Important alerts that were marked as read but are not solved: not in the heading, yet the page must not look as if nothing is wrong. */
export const readBad = (alerts: AlertItem[]) => alerts.filter((a) => a.read && a.level === "bad" && a.code !== "svc.down").length;
