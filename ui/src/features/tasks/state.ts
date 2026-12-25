import { t } from "../../i18n";
import { statusTone, type Tone } from "../../ui";
import { taskStatus } from "../manage/text";

export type Kind = "worker" | "job";

/**
 * Meaning of the launchd status per kind of task. "terjadwal" means loaded but with no running process: normal for a cron job between two schedules, but a
 * worker must always be running, so there it means that the process stopped and launchd waits before starting it again.
 * `why`: the key of an explanation for states that cannot be guessed from their name.
 */
export function taskState(kind: Kind, status: string): { label: string; tone: Tone; why?: string } {
  if (kind === "worker" && status === "terjadwal") return { label: t("dev.task.st.down"), tone: "bad", why: "dev.task.downWhy" };
  if (status === "tidak dimuat") return { label: taskStatus(status), tone: "bad", why: "dev.task.unloadedWhy" };
  return { label: taskStatus(status), tone: statusTone(status) };
}

/** Exit code of the last run with its meaning. "-" means that it has never finished, not that it failed. */
export function lastResult(exit: string): { label: string; tone: Tone } {
  if (!/^-?\d+$/.test(exit)) return { label: t("dev.task.exit.none"), tone: "mute" };
  return exit === "0" ? { label: t("dev.task.exit.ok"), tone: "ok" } : { label: t("dev.task.exit.bad", { n: exit }), tone: "bad" };
}
