import { failReason, lastLineText } from "../../jobs";
import { t } from "../../i18n";
import { sentence } from "../../ui";

/**
 * Sebab job gagal dalam satu kalimat: baris penolakan `lab` terakhir, atau baris keluaran terakhir.
 * Log Composer, PECL, dan pemindahan data bisa ribuan baris dan mendorong tombol dialog keluar layar.
 */
export function jobReason(out: string): string {
  const lab = out.split("\n").filter((l) => l.startsWith("lab: ")).pop();
  return (lab ? failReason(lab) : lastLineText(out)).trim();
}

/** Isi kotak galat untuk job yang gagal: sebabnya, lalu tempat log lengkapnya. */
export function jobFail(out: string): string {
  const why = sentence(jobReason(out)) || t("ops.failed");
  return `${/[.!?…]$/.test(why) ? why : `${why}.`} ${t("ops.in.fullLog")}`;
}
