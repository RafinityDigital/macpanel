import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { confNote } from "../manage/text";
import { History } from "lucide-react";
import { errText, fmtTime, get, getRole, post } from "../../api";
import { Alert, Card, EmptyState, FormEnd, Modal, Send, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { useNoteExpire } from "../ui/useExpire";

export function ConfigEditor({ name, system, onSaved, onDirty }: { name: string; system: boolean; onSaved: () => void; onDirty?: (d: boolean) => void }) {
  const t = useT();
  const { data, error, loading, reload } = useLoad(() => get<{ content: string; sha: string; versions: { id: number; at: number; user: string; note: string }[] }>(`/api/sites/${name}/config`), [name]);
  const [text, setText] = useState("");
  // The server version that the edits are based on. Reload (navbar button) must not discard unsaved edits.
  const [base, setBase] = useState<{ content: string; sha: string } | null>(null);
  const force = useRef(false);
  const [busy, setBusy] = useState(false);
  /** The version whose restore was requested while the editor holds unsaved changes. */
  const [ask, setAsk] = useState<number | null>(null);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(msg, () => setMsg(null));
  const dirty = !!base && text !== base.content;
  // A layout effect: once the page says "Saved", another tab must open without a question. A normal effect runs a moment later.
  useLayoutEffect(() => {
    onDirty?.(dirty);
    return () => onDirty?.(false);
  }, [dirty, onDirty]);
  const take = (d: { content: string; sha: string }) => {
    force.current = false;
    setBase({ content: d.content, sha: d.sha });
    setText(d.content);
  };
  useEffect(() => {
    if (data && (!dirty || force.current)) take(data);
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps
  const moved = dirty && !!data && data.sha !== base.sha;
  const save = async () => {
    if (!base) return;
    setBusy(true);
    setMsg(null);
    try {
      await post(`/api/sites/${name}/config`, { content: text, sha: base.sha });
      setMsg({ tone: "ok", text: t("dev.conf.applied") });
      force.current = true;
      reload();
      onSaved();
    } catch (x) {
      setMsg({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  const restore = async (id: number) => {
    setAsk(null);
    setBusy(true);
    setMsg(null);
    try {
      await post(`/api/sites/${name}/restore`, { id });
      setMsg({ tone: "ok", text: t("dev.conf.restored", { id }) });
      force.current = true;
      reload();
      onSaved();
    } catch (x) {
      setMsg({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="stack-l">
      <Card title={t("dev.conf.title")}>
        <State loading={loading && !data} error={error} stale={!!data} onRetry={reload}>
          <p className="small muted">
            {t("dev.conf.note1")} <span className="mono">include .../tailnet_only.conf</span>. {t("dev.conf.note2")} <span className="mono">nginx -t</span>{t("dev.conf.note3")}
          </p>
          <label className="sr" htmlFor="conf-text">{t("dev.conf.content")}</label>
          <textarea data-read id="conf-text" className="mono editor" value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} readOnly={system || getRole() === "viewer"} rows={22} />
          {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
          {moved && (
            <>
              <Alert tone="warn">{t("manage.conf.changed")}</Alert>
              <div>
                <button type="button" className="btn" onClick={() => take(data)}>{t("manage.conf.load")}</button>
              </div>
            </>
          )}
          {!system && (
            <FormEnd className="form-end form-end-start" why={!dirty ? t("form.clean") : moved && t("form.above")} ready={t("form.unsaved")}>
              <Send type="button" busy={busy} onClick={save}>{busy ? t("dev.conf.applying") : t("dev.conf.saveApply")}</Send>
            </FormEnd>
          )}
        </State>
      </Card>
      {data && (
        <Card title={t("dev.conf.history")}>
          {data.versions.length === 0 ? (
            <EmptyState kind="start" compact icon={History} title={t("empty.confhist.t")} desc={t("empty.confhist.d")} />
          ) : (
            <ul className="list">
              {data.versions.map((v) => (
                <li key={v.id} className="list-row">
                  <div>
                    <p><span className="mono">#{v.id}</span> {confNote(v.note)}</p>
                    <p className="small muted">{t("dev.conf.by", { time: fmtTime(v.at), user: v.user })}</p>
                  </div>
                  {!system && (
                    <button className="btn" onClick={() => (dirty ? setAsk(v.id) : void restore(v.id))} disabled={busy}>{t("dev.conf.restore")}<span className="sr"> {t("dev.conf.versionN", { id: v.id })}</span></button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
      {ask !== null && (
        <Modal title={t("dev.sd.unsaved")} onClose={() => setAsk(null)}>
          <div className="stack">
            <p>{t("dev.conf.restoreDirty", { id: ask })}</p>
            <div className="row-end">
              <button className="btn" data-autofocus onClick={() => setAsk(null)}>{t("dev.sd.stay")}</button>
              <button className="btn btn-danger" onClick={() => void restore(ask)}>{t("dev.conf.restoreAnyway")}</button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
