import { useState } from "react";
import { ChartColumn } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { getRole, isOperator } from "../../role";
import { Alert, Card, State, usePoll } from "../../ui";
import { ReportView } from "../analytics/ReportView";
import type { Report } from "../analytics/model";
import { notRecorded } from "../analytics/notRecorded";
import { PeriodPicker } from "../waf/PeriodPicker";
import type { Period } from "../waf/model";

/** Visits of one site, added up by the panel from the nginx log. */
export function Traffic({ name }: { name: string }) {
  const t = useT();
  const [days, setDays] = useState<Period>(7);
  const q = usePoll(() => get<Report>(`/api/sites/${name}/traffic?days=${days}`), 30000, [name, days]);
  // Not the numbers of the period before while the new ones are on their way.
  const d = q.data?.days === days ? q.data : null;
  const none = !!d && d.requests === 0 && d.blocked === 0;
  const state = (
    <State loading={!d} error={q.error} stale={!!d} empty={none} emptyState={d?.on ? { kind: "start", compact: true, icon: ChartColumn, title: t(d.first ? "dev.traffic.noneNow" : "dev.traffic.none"), desc: t("empty.traffic.d") } : { ...notRecorded(t), compact: true }} onRetry={q.reload}>
      {d && <ReportView d={d} />}
    </State>
  );
  return (
    <div className="stack-l">
      <div className="an-bar"><PeriodPicker value={days} onChange={setDays} />{!isOperator() && <a className="btn" href="#/analitik">{t("an.openAll")}</a>}</div>
      {d && !d.on && !none && <Alert tone="warn">{getRole() === "admin" ? <>{t("dev.traffic.off")} <a href="#/waf">{t("nav.waf")}</a></> : t("dev.traffic.offAsk")}</Alert>}
      {d && !none ? state : <Card title={t("dev.traffic.title")}>{state}</Card>}
    </div>
  );
}
