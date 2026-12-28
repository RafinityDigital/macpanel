import { useState } from "react";
import { ChartColumn } from "lucide-react";
import { get } from "../api";
import { useT } from "../i18n";
import { getRole } from "../role";
import { notRecorded } from "../features/analytics/notRecorded";
import { Alert, PageHead, State, usePoll } from "../ui";
import { ReportView } from "../features/analytics/ReportView";
import { StorageCard } from "../features/analytics/StorageCard";
import type { Report } from "../features/analytics/model";
import { PeriodPicker } from "../features/waf/PeriodPicker";
import type { Period } from "../features/waf/model";

/** The visits of all sites together, and a row for each. */
export default function Analytics() {
  const t = useT();
  const [days, setDays] = useState<Period>(7);
  const q = usePoll(() => get<Report>(`/api/traffic?days=${days}`), 30000, [days]);
  // Not the numbers of the period before while the new ones are on their way.
  const d = q.data?.days === days ? q.data : null;
  const none = !!d && d.requests === 0 && d.blocked === 0;
  return (
    <>
      <PageHead title={t("nav.analytics")} desc={t("an.desc")} action={<PeriodPicker value={days} onChange={setDays} />} />
      <div className="stack-l">
        {d && !d.on && !none && <Alert tone="warn">{getRole() === "admin" ? <>{t("dev.traffic.off")} <a href="#/waf">{t("nav.waf")}</a></> : t("dev.traffic.offAsk")}</Alert>}
        <State loading={!d} error={q.error} stale={!!d} empty={none} emptyState={d?.on ? { kind: "start", icon: ChartColumn, title: t(d.first ? "dev.traffic.noneNow" : "an.empty.t"), desc: t("an.empty.d") } : notRecorded(t)} onRetry={q.reload}>
          {d && <ReportView d={d} />}
        </State>
        <StorageCard onChanged={q.reload} />
      </div>
    </>
  );
}
