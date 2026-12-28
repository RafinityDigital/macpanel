import { useT } from "../../i18n";
import { Chip } from "../../ui";
import { skippedName } from "./engines";

/** A partial backup: names the databases left out because they could not be dumped (usually stopped). Not shown for a complete backup. */
export function PartialNote({ skipped }: { skipped?: readonly string[] | null }) {
  const t = useT();
  if (!skipped?.length) return null;
  return (
    <span className="loc-cell small">
      <Chip tone="warn">{t("ops.bk.partial")}</Chip>
      <span>{t("ops.bk.partialWhat", { names: skipped.map(skippedName).join(", ") })}</span>
    </span>
  );
}
