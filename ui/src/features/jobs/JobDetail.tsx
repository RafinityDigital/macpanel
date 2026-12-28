import { useEffect, useMemo, useState } from "react";
import { Copy } from "lucide-react";
import { fmtTime, get } from "../../api";
import { fmtDur, isActive, jobLabel, jobStatusText, jobSummary, serverNow, type JobRowInfo } from "../../jobs";
import { Chip, EmptyState, Modal, State, statusTone, usePoll } from "../../ui";
import { useLang, useT } from "../../i18n";
import { labOutput } from "../../serverText";

type Job = JobRowInfo;

export function StatusChip({ s }: { s: string }) {
  useT(); // updates when the language changes
  return <Chip tone={statusTone(s)} busy={s === "berjalan"}>{jobStatusText(s)}</Chip>;
}

const SUM_TONE = { ok: "ok", done: "ok", fail: "bad", failStep: "bad", strong: "bad", partial: "warn", warn: "warn", tip: "warn" } as const;

/** Summary lines of the result (OK:/GAGAL:/PERINGATAN:/SARAN:) from the lab output, in the UI language. The raw output is still shown separately. */
export function JobSummary({ output, compact }: { output: string; compact?: boolean }) {
  const t = useT();
  const rows = jobSummary(output, compact ? 2 : 4);
  if (!rows.length) return null;
  return (
    <ul className={`job-sum${compact ? " job-sum-compact" : ""}`} aria-label={t("job.sum.title")}>
      {rows.map((r, i) => (
        <li key={i} className={`alert alert-${SUM_TONE[r.kind]}`} title={r.raw}>
          <strong>{r.label}:</strong> {r.text}
        </li>
      ))}
    </ul>
  );
}

/** Job duration: finished = ended-started; still running = until now (server clock); queued = "-". */
export function durationOf(j: Pick<Job, "status" | "started" | "ended">): string {
  if (j.status === "antre" || !j.started) return "-";
  const end = isActive(j.status) ? serverNow() : j.ended || j.started;
  return fmtDur(end - j.started);
}

export function JobDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const t = useT();
  const lang = useLang();
  const [copied, setCopied] = useState(false);
  const [copyFail, setCopyFail] = useState(false);
  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setCopyFail(false);
    } catch {
      setCopyFail(true);
    }
  };
  const d = usePoll(() => get<Job & { output: string }>(`/api/jobs/${id}`), 2000, [id]);
  const j = d.data;
  const live = !!j && isActive(j.status);
  const output = j?.output ?? "";
  const log = useMemo(() => labOutput(output), [output, lang]); // display only; Copy uses the original output
  // stops reloading once the job has finished: usePoll keeps running, but the data no longer changes
  useEffect(() => {
    if (!copied) return;
    const h = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(h);
  }, [copied]);
  return (
    <Modal title={t("ops.job.detail")} onClose={onClose} wide>
      <State loading={d.loading && !j} error={d.error} stale={!!j} onRetry={d.reload} skeleton="rows">
        {j && (
          <div className="stack">
            <p className="mono">{jobLabel(j.action)}</p>
            <dl className="kv">
              <div><dt>{t("apps.col.status")}</dt><dd><StatusChip s={j.status} /></dd></div>
              <div><dt>{t("ops.col.user")}</dt><dd className="mono">{j.user || "-"}</dd></div>
              <div><dt>{t("ops.job.created")}</dt><dd>{fmtTime(j.at)}</dd></div>
              <div><dt>{t("ops.job.waited")}</dt><dd className="mono">{j.started ? fmtDur(j.started - j.at) : live ? fmtDur(serverNow() - j.at) : "-"}</dd></div>
              <div><dt>{t("ops.job.duration")}</dt><dd className="mono">{durationOf(j)}</dd></div>
              {!live && (
                <>
                  <div><dt>{t("ops.job.exit")}</dt><dd className="mono">{j.code}</dd></div>
                </>
              )}
            </dl>
            {j.status === "terputus" && <p className="alert alert-warn" role="status">{t("ops.job.interrupted")}</p>}
            {j.status === "antre" && <p className="small muted">{t("tray.queuedNote")}</p>}
            {j.output && <JobSummary output={j.output} />}
            {j.output ? <pre className="job-out" tabIndex={0} aria-label={t("ops.job.output")}>{log}</pre> : live ? <p className="muted">{t("ops.job.waitOut")}</p> : <EmptyState kind="start" compact title={t("ops.job.noOutput")} />}
            {log !== output && <p className="small muted">{t("job.log.translated", { copy: t("ops.job.copy") })}</p>}
            <div className="row">
              {j.output && (
                <button data-read type="button" className="btn btn-sm" onClick={() => void copy(j.output)}>
                  <Copy size={16} aria-hidden="true" /> {copied ? t("ops.job.copied") : t("ops.job.copy")}
                </button>
              )}
              {copyFail && <span className="small muted" role="status">{t("manage.copyFail")}</span>}
            </div>
          </div>
        )}
      </State>
    </Modal>
  );
}

