export type Kind = "newver" | "runtime" | "service" | "app" | "tool" | "lib" | "panel";
/** The tabs follow the terms of the sidebar: "app" = the Apps page (Homebrew services + npm apps combined). */
export type TabKind = "newver" | "runtime" | "app" | "tool" | "lib";
export type Tab = "all" | TabKind;

export interface U {
  kind: Kind;
  source: "homebrew" | "mise" | "npm" | "git" | "docker";
  name: string;
  from: string;
  to: string;
  pinned: boolean;
  major: boolean;
  upgradable: boolean;
  /** Value sent to /api/updates/apply (e.g. "nginx", "mise:pnpm", "npm:9router", "docker:gitea"). */
  target: string;
  note: string;
  behind?: number;
  /** Installed packages that use this directly ("used by"). */
  used_by?: string[];
  /** Pinned formulas that link this library; with_pinned are updated along, blocked_by causes it to be skipped. */
  pinned_dependents?: string[];
  with_pinned?: string[];
  blocked_by?: string[];
  /** Why a library is skipped by "update all". */
  skip?: "major" | "pinned" | "blocked" | "needs";
  /** This upgrade would also raise a library that is held by a pin (blocked_by), so it is not offered; needs = packages that must be updated first. */
  blocked_libs?: string[];
  needs?: string[];
  /** Assessment for the automatic updates. */
  auto?: boolean;
  auto_reason?: string;
  auto_names?: string[];
  /** Link to the release notes (http/https). */
  homepage?: string;
  /** Panel page for a major version of a runtime/database/service (route id). */
  action_page?: "runtime" | "database" | "aplikasi";
  /** Something happened to this package after the list was read; it can only be installed from a newer list. */
  changed?: boolean;
}

/** Order of the tabs after "All". Libraries come last because they are touched least often. */
export const TAB_KINDS: readonly TabKind[] = ["newver", "runtime", "app", "tool", "lib"];

/** MacPanel itself is not a row in the list of packages: it has a card of its own at the top of the page. */
export type Pkg = U & { kind: Exclude<Kind, "panel"> };
export const isPkg = (u: U): u is Pkg => u.kind !== "panel";

export const tabOf = (u: Pkg): TabKind => (u.kind === "service" ? "app" : u.kind);

export const upTarget = (u: U): string => u.target;

/** Major versions that may be upgraded after a confirmation (allow_major): npm and Docker apps (data is backed up, rollback) and Homebrew CLI tools. */
export const majorApp = (u: U): boolean => u.major && u.upgradable && (u.source === "npm" || u.source === "docker" || (u.source === "homebrew" && u.kind === "tool"));

/** Content of a tab. "All" contains everything except libraries; libraries show as ONE summary row (see libSummary). */
export function rowsFor(items: readonly Pkg[], tab: Tab): Pkg[] {
  if (tab !== "all") return items.filter((u) => tabOf(u) === tab);
  // Sorted like the tabs (new versions, runtimes, apps, tools) so that what has the most impact shows first.
  return items.filter((u) => u.kind !== "lib").sort((a, b) => TAB_KINDS.indexOf(tabOf(a)) - TAB_KINDS.indexOf(tabOf(b)));
}

/** Count per tab. "All" = the number of all items (including libraries), so it always equals the sum of the other tabs. */
export function tabCounts(items: readonly Pkg[]): Record<Tab, number> {
  const c: Record<Tab, number> = { all: 0, newver: 0, runtime: 0, app: 0, tool: 0, lib: 0 };
  for (const u of items) {
    c[tabOf(u)] += 1;
    c.all += 1;
  }
  return c;
}

export interface LibPlan {
  /** Libraries that are part of "update all". */
  ok: U[];
  /** Skipped libraries with their reason (major, pinned, used by a pinned formula without a replacement version). */
  skipped: U[];
  /** Pinned formulas that are updated along (the pin is removed temporarily and then put back). */
  withPinned: string[];
}

/** Split of the libraries for the "Update N libraries" button. Same as lab: skip from the server, plus major/pin as a safety belt. */
export function bulkLibs(items: readonly U[]): LibPlan {
  const libs = items.filter((u) => u.kind === "lib");
  const skipped = libs.filter((u) => !!u.skip || u.major || u.pinned);
  const ok = libs.filter((u) => !skipped.includes(u));
  const withPinned = [...new Set(ok.flatMap((u) => u.with_pinned ?? []))].sort();
  return { ok, skipped, withPinned };
}

/** Target of a #/pembaruan/<package> link: the tab and the query that show that package. Skipped libraries are not in the searchable list (the Skipped section
 *  is always shown in full), and a package without an update opens the normal list. */
export function linkedUpdate(items: readonly U[], name: string): { tab: Tab; q: string } {
  const u = name ? items.find((x) => x.source === "homebrew" && x.name === name) : undefined;
  if (!u) return { tab: "all", q: "" };
  if (u.kind !== "lib") return { tab: "all", q: u.name };
  return { tab: "lib", q: bulkLibs(items).ok.includes(u) ? u.name : "" };
}

export type SkipReason = "major" | "pinned" | "blocked" | "needs";
/** A major library that is also used by a pinned formula without a replacement version shows as "blocked" (the reason that holds it back). */
export const skipReason = (u: U): SkipReason => (u.blocked_by?.length ? "blocked" : (u.skip ?? (u.major ? "major" : u.pinned ? "pinned" : "blocked")));

/** Libraries skipped ONLY because of a major version (or a 0.x minor): may be updated on their own after a confirmation (allow_major).
 *  Libraries that are pinned or used by a pinned formula without a replacement version still have no button (lab refuses them too). */
export const majorLib = (u: U): boolean => u.kind === "lib" && u.source === "homebrew" && u.skip === "major" && !u.pinned && !u.blocked_by?.length;

/** Rows that may be pinned/unpinned: Homebrew tools, services and runtimes (one version per formula). */
export const canPin = (u: U): boolean => u.source === "homebrew" && (u.kind === "tool" || u.kind === "service" || u.kind === "runtime");

/** Page a row comes from (route hash). Homebrew databases -> Databases; other services and npm -> Apps; tools/libraries -> System > Packages. */
export function originPage(u: U): string | null {
  switch (u.kind) {
    case "runtime":
    case "newver":
      return "runtime";
    case "service":
      return /^(postgresql|mysql|mariadb|redis|valkey)(@|$)/.test(u.name) ? "database" : "aplikasi";
    case "app":
      return u.source === "docker" ? "docker" : "aplikasi";
    case "tool":
    case "lib":
      return "sistem/terpasang";
    default:
      return null;
  }
}

/** Major versions handled on another page (runtime/database/service): an "Open in ..." button replaces the disabled button. */
export const actionPage = (u: U): string | null => (u.major && !u.upgradable && u.action_page ? u.action_page : null);

/** Only http/https may become a link (the server already filters; this is a second safety belt). */
export const safeHref = (url?: string): string | null => (url && /^https?:\/\/[A-Za-z0-9.-]+(\/|$)/.test(url) ? url : null);
