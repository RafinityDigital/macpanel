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

export interface Todo { id: string; tone: "bad" | "warn"; href: string; name?: string; alert?: AlertItem }

/** A site alert opens that site, not the list of all sites. */
const alertHref = (a: AlertItem) => {
  const site = /^(?:site|ssl)-(.+)$/.exec(a.id)?.[1];
  return site && a.link === "#/website" ? `#/website/${site}` : a.link;
};

/**
 * What the user needs to do now: services that are down, then other alerts, the important ones first.
 * "Service down" alerts are skipped because the list of services is fresher (30 seconds) than the list of alerts (60 seconds). Alerts that the user marked as
 * read are skipped too: that is what the mark is for.
 */
export function todoOf(bad: { id: string; label: string }[], alerts: AlertItem[]): Todo[] {
  const rows: Todo[] = [
    ...bad.map((s): Todo => ({ id: `svc-${s.id}`, tone: "bad", href: `#/aplikasi/${s.id}`, name: s.label })),
    ...alerts.filter((a) => !a.read && a.code !== "svc.down").map((a): Todo => ({ id: a.id, tone: a.level === "bad" ? "bad" : "warn", href: alertHref(a), alert: a })),
  ];
  return [...rows.filter((r) => r.tone === "bad"), ...rows.filter((r) => r.tone === "warn")];
}

/** Important alerts that were marked as read but are not solved: out of the list, yet the heading must not sound as if nothing is wrong. */
export const readBad = (alerts: AlertItem[]) => alerts.filter((a) => a.read && a.level === "bad" && a.code !== "svc.down").length;
