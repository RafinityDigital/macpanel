import { jobReason } from "../../jobs";
import { t } from "../../i18n";
import { sentence } from "../../ui";

/** Isi kotak galat untuk job yang gagal: sebabnya, lalu tempat log lengkapnya. */
export function jobFail(out: string): string {
  const why = sentence(jobReason(out)) || t("ops.failed");
  return `${/[.!?…]$/.test(why) ? why : `${why}.`} ${t("ops.in.fullLog")}`;
}
