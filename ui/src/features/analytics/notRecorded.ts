import { ChartColumn } from "lucide-react";
import type { Key } from "../../i18n";
import { getRole } from "../../role";
import type { EmptyProps } from "../ui/EmptyState";

/** nginx writes no log for the statistics yet, so waiting for a visit would never help. Only an admin can set it up. */
export const notRecorded = (t: (k: Key) => string): EmptyProps =>
  getRole() === "admin"
    ? { kind: "off", icon: ChartColumn, title: t("an.off.t"), desc: t("an.off.d"), action: { label: t("an.off.go"), href: "#/waf" } }
    : { kind: "off", icon: ChartColumn, title: t("an.off.t"), desc: t("an.off.ask") };
