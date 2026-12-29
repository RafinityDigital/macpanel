import { useCallback, useEffect, useState } from "react";
import { errText, fmtTime, get, post } from "../../api";
import type { AlertItem } from "../../data";
import { useT } from "../../i18n";
import { alertTitle } from "../../serverText";
import { Chip, EmptyState } from "../../ui";
import { alertHref } from "./href";

interface AlertEvent { id: number; level: "bad" | "warn"; alert: AlertItem; at: number; ended: number }

/**
 * Events of the last 30 days: when they appeared and when they were resolved. Clearing removes only the resolved ones.
 * One that is still active leads to its page, like in the list itself; for a resolved one there is nothing left to see there.
 */
export default function AlertHistory({ onGo }: { onGo: () => void }) {
  const t = useT();
  const [rows, setRows] = useState<AlertEvent[] | null>(null);
  const [err, setErr] = useState("");
  const [ask, setAsk] = useState(false);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      setRows((await get<{ events: AlertEvent[] }>("/api/alerts/history")).events);
      setErr("");
    } catch (e) {
      setErr(errText(e));
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  const clear = async () => {
    setBusy(true);
    try {
      await post("/api/alerts/history/clear", {});
      setAsk(false);
      await load();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  const ended = (rows ?? []).filter((r) => r.ended > 0).length;
  const text = (r: AlertEvent) => (
    <>
      <span className="proc-name">{alertTitle(r.alert)}</span>
      <span className="small muted">{r.ended ? t("alerts.hist.range", { from: fmtTime(r.at), to: fmtTime(r.ended) }) : t("alerts.hist.since", { from: fmtTime(r.at) })}</span>
    </>
  );
  return (
    <>
      {err && <p className="small alert-err" role="alert">{err}</p>}
      <div className="proc-list">
        {!rows && !err && <p className="muted small proc-empty">{t("state.loading")}</p>}
        {rows?.length === 0 && <EmptyState kind="ok" compact title={t("alerts.hist.none")} desc={t("alerts.hist.noneHint")} />}
        {rows?.map((r) => (
          <div key={r.id} className={`proc-row alert-row${r.ended ? " read" : ""}`}>
            <span className={`alert-bar ${r.level}`} aria-hidden="true" />
            {r.ended || !r.alert.link
              ? <span className="proc-main alert-link">{text(r)}</span>
              : <a className="proc-main alert-link" href={alertHref(r.alert)} onClick={onGo}>{text(r)}</a>}
            <Chip tone={r.ended ? "mute" : r.level}>{t(r.ended ? "alerts.hist.done" : "alerts.hist.active")}</Chip>
          </div>
        ))}
      </div>
      {ask ? (
        <div className="row alert-ask">
          <span className="small">{t("alerts.hist.sure", { n: ended })}</span>
          <button type="button" data-autofocus className="btn btn-sm" disabled={busy} onClick={() => setAsk(false)}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-sm btn-danger" disabled={busy} onClick={() => void clear()}>{t("alerts.hist.clearGo")}</button>
        </div>
      ) : (
        ended > 0 && <button type="button" className="btn btn-sm alert-all" onClick={() => setAsk(true)}>{t("alerts.hist.clear")}</button>
      )}
      <p className="small muted proc-foot">{t("alerts.hist.foot")}</p>
    </>
  );
}
