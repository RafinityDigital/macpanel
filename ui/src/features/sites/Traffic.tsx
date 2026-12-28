import { useState } from "react";
import { ChartColumn } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { isOperator } from "../../role";
import { Alert, Card, State, usePoll } from "../../ui";
import { ReportView } from "../analytics/ReportView";
import type { Report } from "../analytics/model";
import { PeriodPicker } from "../waf/PeriodPicker";
import type { Period } from "../waf/model";

/** Visits of one site, added up by the panel from the nginx log. */
export function Traffic({ name }: { name: string }) {
  const t = useT();
  const [days, setDays] = useState<Period>(7);
  const q = usePoll(() => get<Report>(`/api/sites/${name}/traffic?days=${days}`), 30000, [name, days]);
  const d = q.data;
  const none = !!d && d.requests === 0 && d.blocked === 0;
  const state = (
    <State loading={q.loading && !d} error={q.error} stale={!!d} empty={none} emptyState={{ kind: "start", compact: true, icon: ChartColumn, title: t(d?.first ? "dev.traffic.noneNow" : "dev.traffic.none"), desc: t("empty.traffic.d") }} onRetry={q.reload}>
      {d && <ReportView d={d} />}
    </State>
  );
  return (
    <div className="stack-l">
      <div className="an-bar"><PeriodPicker value={days} onChange={setDays} />{!isOperator() && <a className="btn" href="#/analitik">{t("an.openAll")}</a>}</div>
      {d && !d.on && <Alert tone="warn">{t("dev.traffic.off")} {isOperator() ? t("nav.waf") : <a href="#/waf">{t("nav.waf")}</a>}</Alert>}
      {d && !none ? state : <Card title={t("dev.traffic.title")}>{state}</Card>}
    </div>
  );
}
