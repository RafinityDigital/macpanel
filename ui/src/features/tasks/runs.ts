import { t } from "../../i18n";
import type { Tone } from "../../ui";

/** GET /api/tasks/{kind}/{name}/runs (internal/tasks/runs.go). */
export interface Run {
  start: number;
  end: number | null;
  code: number | null;
  state: "ok" | "failed" | "running" | "stopped" | "cut";
  output: string;
}

export interface RunHistory {
  name: string;
  recording: boolean;
  now: number;
  day: { runs: number; failed: number; median: number | null; longest: number | null };
  /** Newest first. */
  runs: Run[];
}

const TONE: Record<Run["state"], Tone> = { ok: "ok", failed: "bad", running: "info", stopped: "mute", cut: "warn" };

export function runState(r: Pick<Run, "state" | "code">): { label: string; tone: Tone } {
  return { label: r.state === "failed" ? t("dev.task.exit.bad", { n: r.code ?? "?" }) : t(`dev.runs.s.${r.state}`), tone: TONE[r.state] ?? "mute" };
}
