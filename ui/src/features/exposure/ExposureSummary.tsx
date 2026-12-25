import { ShieldAlert, ShieldCheck } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { Card, State, usePoll } from "../../ui";
import type { FwStatus } from "../firewall/model";
import { exRows, summary, type ExView } from "./model";

/** One sentence on Monitor; the list and its actions are in System > Firewall & ports. */
export default function ExposureSummary() {
  const t = useT();
  const q = usePoll(() => get<ExView>("/api/exposure"), 60000);
  const fw = usePoll(() => get<FwStatus>("/api/firewall"), 60000);
  const s = q.data ? summary(q.data, exRows(q.data, fw.data)) : null;
  return (
    <Card title={t("system.ex.title")} icon={s?.bad ? ShieldAlert : ShieldCheck}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={() => void q.reload()}>
        {s && (
          <div className="row sec-link">
            <p>{s.text}</p>
            <a className="btn btn-sm" href="#/sistem/keamanan">{t("system.ex.goto")}</a>
          </div>
        )}
      </State>
    </Card>
  );
}
