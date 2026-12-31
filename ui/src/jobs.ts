import { useSyncExternalStore } from "react";
import { get } from "./api";
import { t } from "./i18n";
import { cutName, failReason, jobStatusText, labOutput, summaryLine, type SumLine } from "./serverText";

export type JobStatus = "antre" | "berjalan" | "ok" | "gagal" | "timeout" | "terputus" | "sebagian";

export interface TrackedJob {
  id: number;
  label: string;
  status: JobStatus;
  output: string;
  dismissed: boolean;
  /** Unix seconds (server clock) when the job was created / started running; 0 = not known yet. */
  at: number;
  started: number;
  /** Raw action of the server ("update_apply gh"); "" before the first response. */
  action?: string;
}

/** A row from /api/jobs/active and /api/jobs. */
export interface JobRowInfo {
  id: number;
  at: number;
  started: number;
  ended: number;
  action: string;
  status: JobStatus;
  user: string;
  code: number;
  size: number;
  /** One-line reason for a failed job (server text; show it through failReason). */
  reason?: string;
}

export const isActive = (s: string): boolean => s === "antre" || s === "berjalan";

let jobs: TrackedJob[] = [];
const listeners = new Set<() => void>();
const emit = () => {
  jobs = [...jobs];
  listeners.forEach((l) => l());
};

export const useTrackedJobs = () =>
  useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => jobs,
  );

/** How many jobs with this action have ended since the page was opened. A dependency for a view of what they change, wherever they were started. */
export const useEnded = (action: string): number => useTrackedJobs().filter((j) => j.action?.split(" ")[0] === action && !isActive(j.status)).length;

/** The current list without a subscription; used by tests. */
export const snapshotJobs = (): readonly TrackedJob[] => jobs;

export function dismissJob(id: number) {
  const j = jobs.find((x) => x.id === id);
  if (j) j.dismissed = true;
  emit();
}

/** Offset of the server clock from the browser clock (seconds), updated on every sync. Keeps the elapsed time right when the two machines' clocks differ. */
let serverOffset = 0;
export const serverNow = (): number => Math.floor(Date.now() / 1000) + serverOffset;

/** How long a job has been running (or waiting), in seconds, never negative. */
export function elapsedSec(j: Pick<TrackedJob, "at" | "started" | "status">): number {
  const from = j.status === "antre" ? j.at : j.started || j.at;
  return from ? Math.max(0, serverNow() - from) : 0;
}

/** 75 -> "1m 15s", 3700 -> "1h 01m". Netral bahasa. */
export function fmtDur(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${String(s % 60).padStart(2, "0")}s`;
  return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
}

/** Turns a raw action name ("docker_app_install phpmyadmin") into a sentence if it has a translation; otherwise it is shown as it is.
 *  The same action with a different meaning when it has a detail (docker_start without a detail = Docker, with a detail = container) uses the .with key.
 *  A detail that begins with what was done ("site_maintenance on shop") has a key for each of those words: job.site_maintenance.on. */
export function jobLabel(action: string): string {
  const [act, ...rest] = action.split(" ");
  const has = (key: string) => t(key) !== key;
  const deed = `job.${act}.${rest[0]}`;
  const done = has(deed) && (rest.length > 1 || !t(deed).includes("{detail}")) ? `.${rest.shift()}` : ""; // alone it can also be a name
  const bare = rest[rest.length - 1] === "isolate=off";
  if (bare) rest.pop();
  const time = /^ttl=(\d+)m?$/.exec(rest[rest.length - 1] ?? "")?.[1];
  if (time) rest[rest.length - 1] = time === "0" ? t("job.ttl.none") : t("job.ttl", { time: fmtDur(Number(time) * 60) });
  if (bare) rest.push(t("job.unisolated"));
  const detail = rest.join(" ");
  const key = !done && detail && has(`job.${act}.with`) ? `job.${act}.with` : `job.${act}${done}`;
  const s = t(key, { detail });
  return s === key ? action : s.trim();
}

/** The result summary lines (OK:/GAGAL:/PERINGATAN KERAS:/...) of the job output, translated; at most the last `max` lines.
 *  The raw output of lab is still shown as it is below them. */
export function jobSummary(out: string, max = 4): SumLine[] {
  const rows: SumLine[] = [];
  for (const l of out.split("\n")) {
    const s = summaryLine(l);
    if (s) rows.push(s);
  }
  return rows.slice(-max);
}

/** The last line as short progress, in the UI language when it is known; output of other tools as it is. */
export function lastLineText(out: string): string {
  const l = lastLine(out);
  const s = l ? summaryLine(l) : null;
  return s ? `${s.label}: ${s.text}` : labOutput(l);
}

/** Why a job failed, in one sentence: the last refusal of `lab`, otherwise the last line. The whole log of Composer or PECL runs to thousands of lines. */
export function jobReason(out: string): string {
  const lab = out.split("\n").filter((l) => cutName(l) !== l).pop();
  return (lab ? failReason(lab) : lastLineText(out)).trim();
}

export { failReason, jobStatusText };

/** The last line that contains something, to show short progress. "LANJUT: <folder>" is a message to the UI (features/sites/appCheck.ts). */
export function lastLine(out: string): string {
  const lines = out.split("\n");
  for (let i = lines.length - 1; i >= 0; i--) {
    const l = lines[i].trim();
    if (l && !l.startsWith("LANJUT: ")) return l;
  }
  return "";
}

const trackedPoll = new Set<number>();

/** Tracks an asynchronous job until it finishes, then calls onDone: every 1.5 seconds, and after 35 minutes every 15 seconds.
 *  Never stops while the job is still active, because the button waiting for it would not recover. */
export function trackJob(id: number, label: string, onDone?: (j: TrackedJob) => void) {
  const j: TrackedJob = { id, label, status: "antre", output: "", dismissed: false, at: 0, started: 0 };
  jobs = [j, ...jobs.filter((x) => x.id !== id)];
  emit();
  trackedPoll.delete(id);
  poll(j, onDone);
  void syncActiveJobs();
}

function poll(j: TrackedJob, onDone?: (j: TrackedJob) => void) {
  if (trackedPoll.has(j.id)) return;
  trackedPoll.add(j.id);
  const started = Date.now();
  const tick = async () => {
    try {
      const r = await get<{ status: JobStatus; output: string; at?: number; started?: number; action?: string }>(`/api/jobs/${j.id}`);
      j.status = r.status;
      j.output = r.output;
      if (r.action) j.action = r.action;
      if (r.at) j.at = r.at;
      if (r.started) j.started = r.started;
    } catch {
      /* the network dropped for a moment: try again */
    }
    emit();
    if (j.status === "ok") setTimeout(() => dismissJob(j.id), 8000); // successful ones disappear on their own; failed/timeout stay until closed
    if (isActive(j.status)) {
      setTimeout(tick, Date.now() - started < 35 * 60 * 1000 ? 1500 : 15_000);
    } else {
      trackedPoll.delete(j.id);
      onDone?.(j);
    }
  };
  setTimeout(tick, 600);
}

/**
 * Brings the tray in line with the server: jobs that are queued/running but not yet tracked in this tab (page reloaded, another tab, another device) are
 * tracked again. For jobs that are already tracked only the time is updated.
 */
export async function syncActiveJobs(): Promise<void> {
  let r: { jobs: JobRowInfo[]; now?: number };
  try {
    r = await get<{ jobs: JobRowInfo[]; now?: number }>("/api/jobs/active");
  } catch {
    return;
  }
  if (r.now) serverOffset = r.now - Math.floor(Date.now() / 1000);
  let changed = false;
  for (const row of r.jobs ?? []) {
    const have = jobs.find((x) => x.id === row.id);
    if (have) {
      if (!have.action) {
        have.action = row.action;
        changed = true;
      }
      if (have.at !== row.at || have.started !== row.started) {
        have.at = row.at;
        have.started = row.started;
        changed = true;
      }
      // A response put together before the job finished must not revive it: its tracking has already stopped, so "Running" would stay.
      if (isActive(row.status) && isActive(have.status) && have.status !== row.status) {
        have.status = row.status;
        changed = true;
      }
      continue;
    }
    const j: TrackedJob = { id: row.id, label: jobLabel(row.action), status: row.status, output: "", dismissed: false, at: row.at, started: row.started, action: row.action };
    jobs = [j, ...jobs];
    changed = true;
    poll(j);
  }
  if (changed) emit();
}
