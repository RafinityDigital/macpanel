import { useState } from "react";
import { errText, fmtTime, post } from "../../api";
import { currentLang, useT } from "../../i18n";
import { jobReason, trackJob } from "../../jobs";
import { fmtBytes } from "../../lib";
import { Alert, Card, Chip, ConfirmDialog, Modal } from "../../ui";
import { useNoteExpire } from "../ui/useExpire";
import type { Kept } from "./model";

/** Versions that a restore replaced on this Mac: swap one back, or delete it. */
export function KeptCard({ rows, disabled, onChanged }: { rows: Kept[]; disabled: boolean; onChanged: () => Promise<void> }) {
  const t = useT();
  const [ask, setAsk] = useState<{ k: Kept; what: "undo" | "forget" } | null>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(msg, () => setMsg(null));
  const start = async (k: Kept, what: "undo" | "forget") => {
    const r = await post<{ job: number }>("/api/restore/kept", { id: k.id, action: what, lang: currentLang() });
    setBusy(k.id);
    setMsg(null);
    trackJob(r.job, t(`job.restore_${what}`, { detail: k.name }), async (j) => {
      await onChanged();
      setBusy("");
      setMsg(j.status === "ok" ? { tone: "ok", text: t(`rst.kept.${what}Ok`, { name: k.name }) } : { tone: "bad", text: jobReason(j.output) || t("rst.kept.fail") });
    });
  };
  const swap = async (k: Kept) => {
    setErr("");
    try {
      await start(k, "undo");
      setAsk(null);
    } catch (x) {
      setErr(errText(x));
    }
  };
  const close = () => {
    setAsk(null);
    setErr("");
  };
  const gone = (k: Kept) => k.dbs.filter((d) => !d.ok).map((d) => d.name);
  const has = (k: Kept) => [k.folder ? t("rst.kept.files", { size: fmtBytes(k.kb * 1024) }) : "", ...k.dbs.map((d) => t("rst.kept.db", { name: d.name, engine: d.label }))].filter(Boolean).join(" · ");
  if (rows.length === 0 && !msg) return null;
  return (
    <Card title={t("rst.kept.t")}>
      <div className="stack">
        <p className="small muted">{t("rst.kept.d")}</p>
        {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
        <ul className="rst-list">
          {rows.map((k) => (
            <li key={k.id} className="rst-item rst-off">
              <div>
                <div className="loc-head">
                  <strong>{k.name}</strong>
                  {k.stopped ? <Chip tone="bad">{t("rst.kept.cut")}</Chip> : <Chip tone="mute">{t(`rst.kept.${k.what}`)}</Chip>}
                </div>
                <p className="small muted">{[fmtTime(k.at), has(k)].filter(Boolean).join(" · ")}</p>
                {k.stopped && <p className="small">{t("rst.kept.cutWhy")}</p>}
                {gone(k).length > 0 && <p className="small">{t("rst.kept.gone", { names: gone(k).join(", ") })}</p>}
              </div>
              <div className="row">
                <button className="btn" disabled={disabled || busy !== "" || gone(k).length > 0} onClick={() => setAsk({ k, what: "undo" })}>{t(busy === k.id ? "common.processing" : "rst.kept.undo")}<span className="sr"> {k.name}</span></button>
                <button className="btn btn-danger-ghost" disabled={disabled || busy !== ""} onClick={() => setAsk({ k, what: "forget" })}>{t("apps.remove")}<span className="sr"> {k.name}</span></button>
              </div>
            </li>
          ))}
        </ul>
      </div>
      {ask?.what === "undo" && (
        <Modal title={t("rst.kept.undoT", { name: ask.k.name })} onClose={close}>
          <div className="stack">
            <p>{t("rst.kept.undoD", { what: has(ask.k) || ask.k.name })}</p>
            <p className="small muted">{t("rst.kept.undoSafe")}</p>
            {err && <p className="alert alert-bad pre" role="alert">{err}</p>}
            <div className="row-end">
              <button className="btn" onClick={close}>{t("common.cancel")}</button>
              <button className="btn btn-primary" data-autofocus onClick={() => void swap(ask.k)}>{t("rst.kept.undo")}</button>
            </div>
          </div>
        </Modal>
      )}
      {ask?.what === "forget" && (
        <ConfirmDialog
          title={t("rst.kept.forgetT", { name: ask.k.name })}
          word={ask.k.name}
          verb={t("apps.remove")}
          body={<p>{t(ask.k.stopped ? "rst.kept.forgetCut" : "rst.kept.forgetD")}</p>}
          onConfirm={() => start(ask.k, "forget")}
          onClose={close}
        />
      )}
    </Card>
  );
}
