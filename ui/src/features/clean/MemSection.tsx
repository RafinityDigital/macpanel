import { useState } from "react";
import { ChartBar, CirclePower, Eraser, Gauge, MemoryStick, Power } from "lucide-react";
import { get, post } from "../../api";
import { fmtMem } from "../../lib";
import { t as tr, useT } from "../../i18n";
import { Card, Chip, ConfirmDialog, EmptyState, State, useLoad } from "../../ui";
import { CommandRow } from "../ui/CommandRow";
import { appUsedMb, pressure, PURGE_COMMAND, validSwap, type MemSuggestion, type MemView } from "./model";
import SwapCard from "./SwapCard";

// Ikon: MemoryStick = memori, Gauge = tekanan, ChartBar = pemakai terbesar, CirclePower/Power = matikan layanan opsional, Eraser = lepas cache.

const mb = (v: number | undefined) => (v == null ? tr("fmt.na") : fmtMem(v * 1048576));

export default function MemSection() {
  const t = useT();
  const q = useLoad(() => get<MemView>("/api/mem"));
  const [stop, setStop] = useState<MemSuggestion | null>(null);
  const d = q.data;
  const p = pressure(d?.mem.pressure_free_pct);
  const used = d ? appUsedMb(d.mem) : null;
  const max = Math.max(1, ...(d?.groups.map((x) => x.mb) ?? [1]));
  const sw = d ? validSwap(d.swap) : null;
  return (
    <div className="stack-l">
      <Card title={t("system.mem.title")} icon={MemoryStick}>
        <State loading={q.loading && !q.data} error={q.error} stale={!!d} onRetry={q.reload}>
          {d && (
            <>
              <p className="with-icon">
                <Gauge aria-hidden="true" size={16} /> {t("system.mem.pressure")} <Chip tone={p.tone}>{p.label}{d.mem.pressure_free_pct != null ? ` ${t("system.mem.pctFree", { pct: d.mem.pressure_free_pct })}` : ""}</Chip>
              </p>
              <ul className="list">
                <li className="list-row"><span>{t("system.mem.total")}</span><span className="mono">{mb(d.mem.total_mb)}</span></li>
                <li className="list-row"><span>{t("system.mem.used")}</span><span className="mono">{used == null ? t("fmt.na") : mb(used)}</span></li>
                <li className="list-row"><span>{t("system.mem.cache")}</span><span className="mono">{mb(d.mem.inactive_mb)}</span></li>
                {!sw && <li className="list-row"><span>{t("system.mem.swap")}</span><span className="mono">{d.mem.swap_used_mb == null ? t("fmt.na") : mb(d.mem.swap_used_mb)}</span></li>}
              </ul>
              <p className="small muted">{t("system.mem.note")}</p>
            </>
          )}
        </State>
      </Card>

      {d && (
        <>
          {sw && <SwapCard swap={sw} onChanged={q.reload} />}

          <Card title={t("system.mem.top")} icon={ChartBar}>
            <ul className="bars">
              {d.groups.map((x) => (
                <li key={x.label} className="bar-row">
                  <span className="bar-name">{x.label}{x.procs > 1 ? ` ${t("system.mem.procs", { n: x.procs })}` : ""}</span>
                  <span className="bar-track" aria-hidden="true"><span className="bar-fill" style={{ width: `${Math.max(1, (x.mb / max) * 100)}%` }} /></span>
                  <span className="mono bar-val">{mb(x.mb)}</span>
                </li>
              ))}
            </ul>
            <p className="small muted">{t("system.mem.topNote")}</p>
          </Card>

          <Card title={t("system.mem.sugg")} icon={CirclePower}>
            {d.suggestions.length === 0 ? (
              <EmptyState kind="ok" compact title={t("system.mem.suggNone")} />
            ) : (
              <ul className="list">
                {d.suggestions.map((s) => (
                  <li key={s.id} className="list-row clean-row">
                    <div>
                      <p>{s.label}{s.mb != null ? <span className="mono"> · ±{mb(s.mb)}</span> : null}</p>
                      <p className="small muted">{s.text}</p>
                    </div>
                    <button className="btn" onClick={() => setStop(s)}><Power aria-hidden="true" size={16} /> {t("system.mem.off")}</button>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title={t("system.mem.purge")} icon={Eraser}>
            <p className="small muted">{d.purge_note} {t("system.mem.purgeNote")}</p>
            <p className="small muted">{t("system.mem.purgeRoot")}</p>
            <CommandRow cmd={PURGE_COMMAND} />
          </Card>
        </>
      )}

      {stop && (
        <ConfirmDialog
          title={t("system.mem.offTitle", { name: stop.label })}
          word={stop.id}
          verb={t("system.mem.offVerb")}
          onClose={() => setStop(null)}
          body={<p>{stop.text} {t("system.mem.offBody")}</p>}
          onConfirm={async () => {
            await post(`/api/services/${stop.id}/stop`, {});
            q.reload();
          }}
        />
      )}
    </div>
  );
}
