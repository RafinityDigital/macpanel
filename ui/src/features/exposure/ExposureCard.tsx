import { useEffect, useRef, useState } from "react";
import { ShieldAlert, ShieldBan, ShieldCheck } from "lucide-react";
import { errText, fmtTime, post } from "../../api";
import { useT } from "../../i18n";
import { errMsg } from "../../serverText";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, State } from "../../ui";
import BlockDialog from "../firewall/BlockDialog";
import type { FwStatus } from "../firewall/model";
import { useNoteExpire } from "../ui/useExpire";
import { Fold } from "../ui/Fold";
import { blockOff, blockable, displayName, entryName, exRows, isDefaultEntry, localServices, statusInfo, summary, type ExItem, type ExRow, type ExView } from "./model";

// Icons: ShieldAlert when a service needs attention, ShieldCheck when not (different shapes, so it does not depend on color alone). ShieldBan = block.

type Note = { tone: "ok" | "bad"; text: string } | null;

interface Props {
  q: { data: ExView | null; error: string; loading: boolean; reload: () => Promise<void> };
  /** The firewall status in force; null until it has been read. */
  fw: FwStatus | null;
  fwReload: () => Promise<void>;
  /** SSH login with a key only; null when unknown. */
  sshKeyOnly: boolean | null;
}

/** Services that can be reached from outside this Mac, with the actions in their row: block, or mark as intended. */
export default function ExposureCard({ q, fw, fwReload, sshKeyOnly }: Props) {
  const t = useT();
  const [ask, setAsk] = useState<ExItem | null>(null);
  const [block, setBlock] = useState<ExItem | null>(null);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const [busy, setBusy] = useState("");
  const noteRef = useRef<HTMLDivElement>(null);
  const v = q.data;
  const rows = v ? exRows(v, fw) : [];
  const local = v ? localServices(v.items) : [];
  const sum = v ? summary(v, rows) : null;
  const off = blockOff(fw);

  // The button that was pressed disappears with its status; the focus moves to the result instead of falling back to the top of the page.
  useEffect(() => {
    if (note) noteRef.current?.focus();
  }, [note]);

  const revoke = async (entry: string) => {
    if (busy) return;
    setBusy(entry);
    setNote(null);
    try {
      await post("/api/exposure/revoke", { entry });
      await q.reload();
      setNote({ tone: "ok", text: t("system.ex.revoked", { entry: entryName(entry) }) });
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    } finally {
      setBusy("");
    }
  };

  return (
    <Card title={t("system.ex.title")} icon={sum?.bad ? ShieldAlert : ShieldCheck}>
      <State loading={q.loading && !v} error={q.error} stale={!!v} onRetry={() => void q.reload()}>
        {v && sum && (
          <div className="stack">
            <p role="status" className="px-line">{sum.text}</p>
            {note && <div ref={noteRef} tabIndex={-1} className="ex-note"><Alert tone={note.tone}>{note.text}</Alert></div>}
            {v.now && v.now.errors.length > 0 && <Alert tone="bad">{v.now.errors.map(errMsg).join(" ")}</Alert>}
            {v.now && rows.length === 0 && <EmptyState kind="ok" compact icon={ShieldCheck} title={t("empty.ex.t")} desc={t("empty.ex.d")} />}
            {rows.length > 0 && (
              <div className="tbl-wrap">
                <table className="tbl tbl-stack ex-tbl">
                  <caption className="sr">{t("system.ex.caption")}</caption>
                  <thead>
                    <tr>
                      <th scope="col">{t("apps.col.service")}</th>
                      <th scope="col">{t("apps.col.port")}</th>
                      <th scope="col">{t("apps.col.status")}</th>
                      <th scope="col"><span className="sr">{t("system.action")}</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => {
                      const { item, status } = r;
                      const s = statusInfo(status);
                      const { name, hint, binds } = rowText(r, sshKeyOnly, t);
                      const mark = status === "flagged" && v.can_edit;
                      const canStop = v.can_edit && blockable(r, fw);
                      return (
                        <tr key={item.key}>
                          <th scope="row" className="ex-name">
                            <strong>{name}</strong>
                            <span className="small muted">{hint}</span>
                            {binds && <span className="small muted mono">{binds}</span>}
                          </th>
                          <td data-label={t("apps.col.port")} className="mono">{item.port}</td>
                          <td data-label={t("apps.col.status")}><Chip tone={s.tone}>{s.label}</Chip></td>
                          <td className="cell-end">
                            {(canStop || mark) && (
                              <div className="row">
                                {mark && (
                                  <button type="button" className="btn btn-sm" onClick={() => setAsk(item)}>
                                    {t("system.ex.mark")}<span className="sr"> {t("system.ex.srPort", { name, port: item.port })}</span>
                                  </button>
                                )}
                                {canStop && (
                                  <button type="button" className="btn btn-sm" disabled={off !== ""} aria-describedby={off ? "ex-off" : undefined} aria-label={t("fw.rowBlockAria", { port: item.port })} onClick={() => setBlock(item)}>
                                    <ShieldBan size={16} aria-hidden="true" /> {t("fw.rowBlock")}
                                  </button>
                                )}
                              </div>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            {v.can_edit && off && rows.some((r) => blockable(r, fw)) && <p id="ex-off" className="small muted">{t(off === "pf" ? "system.ex.pfOff" : "system.ex.needHelper")}</p>}
            {local.length > 0 && (
              <Fold title={t("system.ex.localN", { n: local.length })}>
                <p className="small mono ex-local">{local.join(", ")}</p>
              </Fold>
            )}
            <Fold title={t("system.ex.allowTitle")} meta={String(v.allowed.length)}>
              <p className="small muted">{t("system.ex.allowHint")}</p>
              {v.allowed.length === 0 ? (
                <EmptyState kind="start" compact title={t("empty.exallow.t")} desc={t("empty.exallow.d")} />
              ) : (
                <ul className="list">
                  {v.allowed.map((e) => (
                    <li key={e} className="list-row">
                      <span>
                        {entryName(e)}
                        {isDefaultEntry(e, v.defaults) && <span className="muted small"> {t("system.ex.default")}</span>}
                      </span>
                      {v.can_edit && (
                        <button type="button" className="btn btn-sm" aria-disabled={busy === e} onClick={() => void revoke(e)}>
                          {busy === e ? t("system.ex.revoking") : t("system.ex.revoke")}
                          <span className="sr"> {entryName(e)}</span>
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {!v.can_edit && <p className="small muted">{t("system.ex.adminOnly")}</p>}
            </Fold>
            <Fold title={t("proxy.more")}>
              {v.now && <p className="small">{t("system.ex.checked", { at: fmtTime(v.now.at), ip: v.now.lan_ip ?? t("system.ex.noip"), min: Math.round(v.interval / 60), samples: v.confirm_samples })}</p>}
              <p className="small">{t("system.ex.limit")}</p>
            </Fold>
          </div>
        )}
      </State>
      {block && (
        <BlockDialog
          port={block.port}
          name={displayName(block)}
          onClose={() => setBlock(null)}
          onDone={async () => {
            await fwReload();
            setNote({ tone: "ok", text: t("fw.applied", { port: block.port }) });
          }}
        />
      )}
      {ask && (
        <ConfirmDialog
          title={t("system.ex.confirmTitle", { name: displayName(ask), port: ask.port })}
          word={t("system.ex.word")}
          verb={t("system.ex.mark")}
          body={<p>{t("system.ex.confirmBody", { entry: entryName(ask.key) })}</p>}
          onConfirm={async () => {
            await post("/api/exposure/allow", { entry: ask.key });
            await q.reload();
            setNote({ tone: "ok", text: t("system.ex.allowed", { entry: entryName(ask.key) }) });
          }}
          onClose={() => setAsk(null)}
        />
      )}
    </Card>
  );
}

/** Name, explanation, and address of one row. */
function rowText(r: ExRow, sshKeyOnly: boolean | null, t: ReturnType<typeof useT>) {
  const { item, status } = r;
  const open = status === "allowed" || status === "flagged";
  const ssh = item.hidden && item.port === 22;
  const hint =
    open && ssh ? t(sshKeyOnly === null ? "system.ex.ssh.unknown" : sshKeyOnly ? "system.ex.ssh.key" : "system.ex.ssh.pw")
    : status === "allowed" && item.proc === "nginx" ? t("system.ex.nginx")
    : statusInfo(status).hint;
  const binds = r.binds.filter((b) => b !== "?").map((b) => (b === "*" ? t("system.ex.bindAny") : b));
  return { name: displayName(item), hint, binds: status === "tailnet" ? binds.join(", ") : "" };
}
