import type { AlertItem } from "../../data";

export interface HeroSvc { installed: boolean; optional: boolean; state: string; label: string }

/** Health summary of the services for the Overview heading. "all" only when ALL installed services are running; optional services that are off on purpose give
 *  "core" (the heading and the count must not contradict each other). Without installed services ("none") nothing can be called running. */
export function heroOf<T extends HeroSvc>(services: T[]) {
  const installed = services.filter((s) => s.installed);
  const bad = installed.filter((s) => !s.optional && s.state !== "running");
  const offOptional = installed.filter((s) => s.optional && s.state !== "running");
  const running = installed.filter((s) => s.state === "running").length;
  const kind: "none" | "bad" | "core" | "all" = !installed.length ? "none" : bad.length ? "bad" : offOptional.length ? "core" : "all";
  return { kind, bad, offOptional, running, total: installed.length };
}

export interface Todo { id: string; tone: "bad" | "warn"; href: string; name?: string; alert?: AlertItem }

/** A site alert opens that site, not the list of all sites. */
const alertHref = (a: AlertItem) => {
  const site = /^(?:site|ssl)-(.+)$/.exec(a.id)?.[1];
  return site && a.link === "#/website" ? `#/website/${site}` : a.link;
};

/**
 * What the user needs to do now: services that are down, then other alerts, the important ones first.
 * "Service down" alerts are skipped because the list of services is fresher (30 seconds) than the list of alerts (60 seconds).
 */
export function todoOf(bad: { id: string; label: string }[], alerts: AlertItem[]): Todo[] {
  const rows: Todo[] = [
    ...bad.map((s): Todo => ({ id: `svc-${s.id}`, tone: "bad", href: `#/aplikasi/${s.id}`, name: s.label })),
    ...alerts.filter((a) => a.code !== "svc.down").map((a): Todo => ({ id: a.id, tone: a.level === "bad" ? "bad" : "warn", href: alertHref(a), alert: a })),
  ];
  return [...rows.filter((r) => r.tone === "bad"), ...rows.filter((r) => r.tone === "warn")];
}
