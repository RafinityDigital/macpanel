import { useState } from "react";
import { ChartBar, MemoryStick, Power } from "lucide-react";
import { get, post } from "../../api";
import { fmtMem } from "../../lib";
import { t as tr, useT } from "../../i18n";
import { Alert, Card, ConfirmDialog, State, useLoad } from "../../ui";
import SwapCard from "../clean/SwapCard";
import { appUsedMb, groupName, memLevel, suggestionText, validSwap, type MemSuggestion, type MemView } from "../clean/model";
import UsageRows from "../volumes/UsageRows";

// Ikon: MemoryStick = memori, ChartBar = pemakai terbesar, Power = hentikan layanan.

const mb = (v: number | null | undefined) => (v == null ? tr("fmt.na") : fmtMem(v * 1048576));

/** Tab Memori: cukup atau tidak, siapa pemakai terbesar, apa yang bisa dihentikan, lalu swap. */
export default function MemTab() {
  const t = useT();
  const q = useLoad(() => get<MemView>("/api/mem"));
  const [stop, setStop] = useState<MemSuggestion | null>(null);
  const [done, setDone] = useState("");
  const d = q.data;
  const sw = d ? validSwap(d.swap) : null;
  const level = d ? memLevel(d) : null;
  return (
    <div className="stack-l">
      <Card title={t("system.mem.title")} icon={MemoryStick}>
        <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
          {d && (
            <div className="stack">
              <p className="px-line" role="status">{t(`system.mem.lv.${level ?? "unknown"}`)}</p>
              <p>{t(`system.mem.next.${level ?? "unknown"}`)}</p>
              <p className="small muted">{t("system.mem.usedOf", { used: mb(appUsedMb(d.mem)), total: mb(d.mem.total_mb) })}</p>
              <details className="px-more">
                <summary>{t("proxy.more")}</summary>
                <div className="stack">
                  <p className="small">{t("system.mem.note", { cache: mb(d.mem.inactive_mb) })}</p>
                  <p className="small">{t("system.mem.usedHow")}</p>
                </div>
              </details>
            </div>
          )}
        </State>
      </Card>

      {d && (
        <>
          {d.groups.length > 0 && (
            <Card title={t("system.mem.top")} icon={ChartBar}>
              <UsageRows rows={d.groups.map((x) => ({ name: `${groupName(x.label)}${x.procs > 1 ? ` ${t("system.mem.procs", { n: x.procs })}` : ""}`, bytes: x.mb * 1048576, size: mb(x.mb) }))} used={0} label={t("system.mem.top")} />
              <p className="small muted">{t("system.mem.topNote")}</p>
            </Card>
          )}

          {(d.suggestions.length > 0 || done) && (
            <Card title={t("system.mem.sugg")} icon={Power}>
              <p className="small muted">{t("system.mem.suggHint")}</p>
              {done && <Alert tone="ok">{done}</Alert>}
              <ul className="list">
                {d.suggestions.map((s) => (
                  <li key={s.id} className="list-row clean-row">
                    <div>
                      <p>{s.label}</p>
                      <p className="small muted">{suggestionText(s)}{s.mb != null ? ` ${t("system.mem.uses", { size: mb(s.mb) })}` : ""}</p>
                    </div>
                    <button type="button" className="btn" onClick={() => setStop(s)}>
                      <Power aria-hidden="true" size={16} /> {t("apps.stop")}
                      <span className="sr"> {s.label}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          {sw && <SwapCard swap={sw} onChanged={q.reload} />}
        </>
      )}

      {stop && (
        <ConfirmDialog
          title={t("apps.confirm.stop", { name: stop.label })}
          word={stop.id}
          verb={t("apps.stop")}
          onClose={() => setStop(null)}
          body={<p>{suggestionText(stop)} {t("system.mem.offBody")}</p>}
          onConfirm={async () => {
            await post(`/api/services/${stop.id}/stop`, {});
            setDone(t("system.mem.stopped", { name: stop.label }));
            void q.reload();
          }}
        />
      )}
    </div>
  );
}
