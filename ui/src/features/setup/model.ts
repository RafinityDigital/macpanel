import { useEffect, useRef } from "react";
import { get } from "../../api";
import { t, useLang } from "../../i18n";
import { isActive, useTrackedJobs, type TrackedJob } from "../../jobs";
import { useSharedPoll } from "../../sharedPoll";
import { sentence } from "../../ui";

/** One item of `macpanel setup check`. `what` and `why` are already in the UI language; `next` = a Terminal command. */
export interface Check {
  id: string;
  /** must = the panel does not work without it, todo = to be done, opt = only if you use it. */
  level: "must" | "todo" | "opt";
  ok: boolean;
  what: string;
  next: string;
  why: string;
}
export interface SetupInfo {
  checks: Check[];
  /** Unix seconds, server clock. */
  checked: number;
  now: number;
  /** The "Start here" card is closed, for every account and device. */
  hidden: boolean;
}

/** What the panel can install, with the name the server uses in the job history. */
export const PARTS = { mariadb: "MariaDB", mysql: "MySQL", pgsql: "PostgreSQL", redis: "Redis", mise: "mise" } as const;
export type Part = keyof typeof PARTS;

/** Service id on the Apps page -> the part that can be installed. */
export const PART_OF_SVC: Record<string, Part | undefined> = { mariadb: "mariadb", mysql: "mysql", postgresql: "pgsql", redis: "redis" };

type Engine = "mariadb" | "mysql" | "pgsql";
export const isEngine = (p: string): p is Engine => p === "mariadb" || p === "mysql" || p === "pgsql";
export const installPath = (p: Part) => (isEngine(p) ? (`/api/db/${p}/install` as const) : (`/api/setup/${p}/install` as const));
/** The job title, the same one jobLabel() builds from the server history after a page reload. */
export const installJob = (p: Part) => t(isEngine(p) ? "job.db_install" : "job.setup_install", { detail: PARTS[p] });
/** Match on the raw server action once it is known: the title stays in the language in which the job was started. */
const installs = (j: TrackedJob, p: Part) => (j.action ? j.action === `${isEngine(p) ? "db_install" : "setup_install"} ${PARTS[p]}` : j.label === installJob(p));

/** `card` = the card on the Overview. Its data is kept apart: once the card is closed, the server no longer runs the checks for it. */
export function useSetup(card = false) {
  const lang = useLang();
  return useSharedPoll<SetupInfo>(`setup-${card ? "card-" : ""}${lang}`, () => get<SetupInfo>(`/api/setup/check?lang=${lang}${card ? "&card=1" : ""}`), 60_000);
}

/** What is still open, in the order that makes sense to do it (the order from lab). Optional parts do not count. */
export const pending = (checks: Check[]) => checks.filter((c) => !c.ok && c.level !== "opt");

const SERVICES = Object.values(PART_OF_SVC) as string[];
/** Steps on the "Start here" card: without installed engines that are down, because the Overview headline right below already names and links them. */
export const steps = (checks: Check[]) => pending(checks).filter((c) => !SERVICES.includes(c.id));

/** Where in the panel an item is solved. null = with the Terminal command (`next`). */
export function placeOf({ id, level }: Pick<Check, "id" | "level">): { href: string; label: string } | null {
  const at = (href: string, key: string, vars?: Record<string, string>) => ({ href, label: t(`setup.go.${key}`, vars) });
  if (level === "opt" && id in PARTS) return at(`#/database/${id}`, "install", { name: PARTS[id as Part] });
  switch (id) {
    case "php":
      return at("#/runtime", "install", { name: "PHP" });
    case "composer":
      return at("#/runtime/composer", "install", { name: "Composer" });
    case "mise":
      return at("#/runtime/mise", "install", { name: "mise" });
    case "database":
      return at("#/database", "database");
    case "mariadb":
    case "mysql":
    case "redis":
      return at(`#/aplikasi/${id}`, "service");
    case "pgsql":
      return at("#/aplikasi/postgresql", "service");
    case "site":
      return at("#/website", "site");
    case "backup":
    case "backup_disk":
    case "backup_secrets":
      return at("#/backup", "backup");
    case "tailscale":
      return at("#/sistem/tailscale", "tailscale");
    default:
      return null;
  }
}

/** Item name at the start of a line. Addresses and program names that are written in lower case stay as they are. */
export const titleOf = (c: Check) => (/^(https?:|mise\b)/.test(c.what) ? c.what : sentence(c.what));
export const whyOf = (c: Check) => (c.why ? sentence(c.why).replace(/([^.!?])$/, "$1.") : "");

/** A part is queued or being installed, whoever started it. */
export function useInstalling() {
  const jobs = useTrackedJobs();
  return (p: Part) => jobs.some((j) => installs(j, p) && isActive(j.status));
}

/** Call `reload` whenever an install ends. Watches the job list, not the dialog: the page can be opened again while the job runs. */
export function useAfterInstall(reload: () => void) {
  const jobs = useTrackedJobs();
  const parts = Object.keys(PARTS) as Part[];
  const active = jobs.filter((j) => isActive(j.status) && parts.some((p) => installs(j, p))).map((j) => j.id);
  const before = useRef<number[]>([]);
  const cb = useRef(reload);
  cb.current = reload;
  const key = active.join();
  useEffect(() => {
    if (before.current.some((id) => !active.includes(id))) cb.current();
    before.current = active;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
}
