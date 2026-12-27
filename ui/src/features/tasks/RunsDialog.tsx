import { get } from "../../api";
import { useT } from "../../i18n";
import { fmtClock } from "../../lib";
import { fmtDur } from "../../jobs";
import { Chip, EmptyState, Modal, State, usePoll } from "../../ui";
import { FilterTabs, Pager, useListView } from "../list/ListTools";
import { Fold } from "../ui/Fold";
import { runState, type Run, type RunHistory } from "./runs";
import type { Kind } from "./state";

/** When a worker or cron job ran, for how long, and why it failed. */
export function RunsDialog({ kind, name, onClose }: { kind: Kind; name: string; onClose: () => void }) {
  const t = useT();
  const { data, error, loading, reload } = usePoll(() => get<{ tasks: RunHistory[] }>(`/api/tasks/${kind}/${name}/runs`), 10000, [kind, name]);
  return (
    <Modal title={t("dev.runs.title", { name })} onClose={onClose} wide>
      <State loading={loading && !data} error={error} stale={!!data} onRetry={reload}>
        <div className="stack">{data?.tasks.map((h) => <History key={h.name} h={h} kind={kind} named={data.tasks.length > 1} />)}</div>
      </State>
    </Modal>
  );
}

function History({ h, kind, named }: { h: RunHistory; kind: Kind; named: boolean }) {
  const t = useT();
  const lv = useListView<Run>(h.runs, (r) => runState(r).label, 10, [{ id: "ok", label: t("dev.runs.s.ok"), test: (r) => r.state === "ok" }, { id: "failed", label: t("dev.runs.f.failed"), test: (r) => r.state === "failed" }]);
  const day = h.day;
  return (
    <section className="stack" aria-label={h.name}>
      {named && <h3 className="mono">{h.name}</h3>}
      {!h.recording && <p className="muted">{t(kind === "worker" ? "dev.runs.offWorker" : "dev.runs.offJob")}</p>}
      {h.runs.length === 0 ? (
        h.recording && <EmptyState kind="start" compact title={t("dev.runs.none")} />
      ) : (
        <>
          <dl className="runs-day">
            <div><dt>{t("dev.runs.day")}</dt><dd>{t(kind === "worker" ? "dev.runs.starts" : "dev.runs.times", { n: day.runs })}</dd></div>
            <div><dt>{t("dev.runs.failed")}</dt><dd className={day.failed ? "bad" : undefined}>{day.failed}</dd></div>
            {kind === "job" && <div><dt>{t("dev.runs.median")}</dt><dd>{day.median == null ? "-" : fmtDur(day.median)}</dd></div>}
            {kind === "job" && <div><dt>{t("dev.runs.longest")}</dt><dd>{day.longest == null ? "-" : fmtDur(day.longest)}</dd></div>}
          </dl>
          <FilterTabs lv={lv} label={t("dev.runs.filter")} />
          <ul className="runs">
            {lv.view.rows.map((r) => {
              const s = runState(r);
              return (
                <li key={r.start}>
                  <span className="runs-row">
                    <time dateTime={new Date(r.start * 1000).toISOString()}>{fmtClock(r.start, true)}</time>
                    <span className="muted">{r.end ? fmtDur(r.end - r.start) : r.state === "running" ? fmtDur(h.now - r.start) : "-"}</span>
                    <Chip tone={s.tone}>{s.label}</Chip>
                  </span>
                  {r.state === "failed" && (r.output ? <Fold title={t("dev.runs.output")}><pre className="logbox mono small" tabIndex={0}>{r.output}</pre></Fold> : <p className="small muted">{t("dev.runs.noOutput")}</p>)}
                </li>
              );
            })}
          </ul>
          <Pager lv={lv} />
        </>
      )}
    </section>
  );
}
