import { jobReason } from "../../jobs";
import { t } from "../../i18n";
import { sentence } from "../../ui";

/** Content of the error box for a failed job: the reason, then where the full log is. */
export function jobFail(out: string): string {
  const why = sentence(jobReason(out)) || t("ops.failed");
  return `${/[.!?…]$/.test(why) ? why : `${why}.`} ${t("ops.in.fullLog")}`;
}
