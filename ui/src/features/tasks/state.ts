import { t } from "../../i18n";
import { statusTone, type Tone } from "../../ui";
import { taskStatus } from "../manage/text";

export type Kind = "worker" | "job";

/**
 * Arti status launchd menurut jenis tugasnya. "terjadwal" berarti dimuat tetapi prosesnya tidak berjalan: wajar untuk cron di antara dua jadwal,
 * tetapi worker harus selalu berjalan, jadi di sana artinya prosesnya berhenti dan launchd menunggu sebelum menyalakannya lagi.
 * `why`: kunci penjelasan untuk keadaan yang tidak bisa ditebak dari namanya.
 */
export function taskState(kind: Kind, status: string): { label: string; tone: Tone; why?: string } {
  if (kind === "worker" && status === "terjadwal") return { label: t("dev.task.st.down"), tone: "bad", why: "dev.task.downWhy" };
  if (status === "tidak dimuat") return { label: taskStatus(status), tone: "bad", why: "dev.task.unloadedWhy" };
  return { label: taskStatus(status), tone: statusTone(status) };
}

/** Kode keluar jalan terakhir beserta artinya. "-" berarti belum pernah selesai, bukan gagal. */
export function lastResult(exit: string): { label: string; tone: Tone } {
  if (!/^-?\d+$/.test(exit)) return { label: t("dev.task.exit.none"), tone: "mute" };
  return exit === "0" ? { label: t("dev.task.exit.ok"), tone: "ok" } : { label: t("dev.task.exit.bad", { n: exit }), tone: "bad" };
}
