export type SchedState = "present" | "recommended" | "unused";
export type QueueState = "present" | "recommended" | "sync" | "unused" | "check";

export interface LaravelProject {
  site: string;
  root: string;
  php: string;
  laravel: string;
  schedule: { count: number; task: string; state: SchedState; name: string; cmd: string; every: string };
  queue: { connection: string; users: number; horizon: boolean; workers: string[]; state: QueueState; name: string; cmd: string };
}

/** Needs attention: there is a suggestion that was not carried out yet. Used for sorting and for the marker. */
export const needsAttention = (p: LaravelProject): boolean => p.schedule.state === "recommended" || p.queue.state === "recommended" || p.queue.state === "check";

/** Projects with suggestions first, then by name; the order is stable. */
export const sortProjects = (ps: readonly LaravelProject[]): LaravelProject[] =>
  [...ps].sort((a, b) => Number(needsAttention(b)) - Number(needsAttention(a)) || a.site.localeCompare(b.site));

export type Make = "scheduler" | "worker";

/** Kind (job/worker) and body of the POST /api/tasks/{kind} request; null when the name is invalid (the UI does not offer to create it). */
export function createRequest(make: Make, p: LaravelProject): { kind: "job" | "worker"; body: Record<string, unknown> } | null {
  const part = make === "scheduler" ? p.schedule : p.queue;
  if (!part.name) return null;
  const body: Record<string, unknown> = { name: part.name, dir: p.root, type: "php", cmd: part.cmd };
  if (p.php) body.php = p.php;
  if (make === "scheduler") {
    body.every = p.schedule.every;
    return { kind: "job", body };
  }
  body.procs = 1;
  return { kind: "worker", body };
}
