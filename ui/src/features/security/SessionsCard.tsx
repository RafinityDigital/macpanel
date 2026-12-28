import { useState } from "react";
import { LogOut, MonitorSmartphone } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { isOperator } from "../../role";
import { fmtAgo } from "../../lib";
import { Alert, Card, Chip, Modal, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { ActionNote } from "../ui/ActionNote";
import { OK_MS, useExpire } from "../ui/useExpire";
import IdleSetting from "./IdleSetting";
import { idleSpan, uaText, type SessionRow } from "./model";

interface Resp {
  sessions: SessionRow[];
  tailnet_error: string | null;
  idle_minutes: number;
  /** Absent on an old server. */
  idle_choices?: number[];
}

/** Name of the tailnet device when known, always together with its IP. */
export function Where({ device, ip }: { device: string; ip: string }) {
  return (
    <span className="sec-where">
      {device && <span className="sec-dev">{device}</span>}
      <span className="mono small muted">{ip || "-"}</span>
    </span>
  );
}

export default function SessionsCard() {
  const t = useT();
  const q = useLoad(() => get<Resp>("/api/me/sessions"));
  const [ask, setAsk] = useState<SessionRow | "others" | null>(null);
  const [msg, setMsg] = useState<{ tone: "ok"; text: string } | null>(null);
  useExpire(msg, () => setMsg(null), OK_MS);
  const list = q.data?.sessions ?? [];
  const others = list.filter((s) => !s.current).length;
  const now = Math.floor(Date.now() / 1000);
  const idle = q.data?.idle_minutes ?? 30;
  const max = idle >= 720; // the same as the absolute limit: naming both would only repeat it
  const done = (m: string) => {
    setMsg({ tone: "ok", text: m });
    void q.reload();
  };
  return (
    <Card
      title={t("sec.sess.title")}
      action={others > 0 ? <button data-own type="button" className="btn" onClick={() => setAsk("others")}><LogOut size={16} aria-hidden="true" /> {t("sec.sess.others")}</button> : undefined}
    >
      <div className="stack">
        <p className="small muted">{t(max ? "sec.sess.helpMax" : "sec.sess.help", { idle: idleSpan(idle) })}</p>
        <ActionNote note={msg} focus />
        {q.data?.tailnet_error && <p className="small muted">{t("sec.tailnetUnknown")}</p>}
        <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload} empty={!!q.data && list.length === 0} emptyState={{ kind: "ok", compact: true, icon: MonitorSmartphone, title: t("sec.sess.none"), desc: t("empty.sess.d") }}>
          <div className="tbl-wrap">
            <table className="tbl tbl-stack sec-tbl">
              <caption className="sr">{t("sec.sess.title")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("sec.col.browser")}</th>
                  <th scope="col">{t("sec.col.where")}</th>
                  <th scope="col">{t("sec.col.started")}</th>
                  <th scope="col">{t("sec.col.lastSeen")}</th>
                  <th scope="col"><span className="sr">{t("sec.col.actions")}</span></th>
                </tr>
              </thead>
              <tbody>
                {list.map((s) => (
                  <tr key={s.id}>
                    <th scope="row">
                      <span className="sec-name">
                        {uaText(s.browser, s.os)}
                        {s.current && <Chip tone="info">{t("sec.thisDevice")}</Chip>}
                      </span>
                    </th>
                    <td data-label={t("sec.col.where")}><Where device={s.device} ip={s.ip} /></td>
                    <td data-label={t("sec.col.started")} className="nowrap">{fmtTime(s.created)}</td>
                    <td data-label={t("sec.col.lastSeen")} className="nowrap" title={fmtTime(s.last_seen)}>{s.current ? t("sec.sess.now") : fmtAgo(now - s.last_seen)}</td>
                    <td className="cell-end">
                      {s.current ? (
                        <span className="small muted">{t("sec.sess.useLogout")}</span>
                      ) : (
                        <button data-own type="button" className="btn btn-sm" onClick={() => setAsk(s)}>
                          {t("sec.sess.revoke")}
                          <span className="sr"> {uaText(s.browser, s.os)} {s.ip}</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </State>
        {q.data?.idle_choices && !isOperator() && <IdleSetting minutes={idle} choices={q.data.idle_choices} onSaved={q.reload} />}
      </div>
      {ask && (
        <RevokeDialog
          target={ask}
          count={others}
          onClose={() => setAsk(null)}
          onDone={(n) => done(ask === "others" ? t("sec.sess.othersDone", { n }) : t("sec.sess.revokeDone"))}
        />
      )}
    </Card>
  );
}

function RevokeDialog({ target, count, onClose, onDone }: { target: SessionRow | "others"; count: number; onClose: () => void; onDone: (n: number) => void }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const all = target === "others";
  const go = async () => {
    setBusy(true);
    setErr("");
    try {
      if (all) {
        const r = await post<{ revoked: number }>("/api/me/sessions/revoke-others", {});
        onDone(r.revoked);
      } else {
        await post("/api/me/sessions/revoke", { id: target.id });
        onDone(1);
      }
      onClose();
    } catch (e) {
      setErr(errText(e));
      setBusy(false);
    }
  };
  return (
    <Modal title={all ? t("sec.sess.othersTitle") : t("sec.sess.revokeTitle")} onClose={onClose}>
      <div className="stack">
        <p>
          {all
            ? t("sec.sess.othersBody", { n: count })
            : t("sec.sess.revokeBody", { what: uaText(target.browser, target.os), where: target.device ? `${target.device} (${target.ip})` : target.ip })}
        </p>
        <p className="small muted">{t("sec.stepupNote")}</p>
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button data-own type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button data-own type="button" className="btn btn-danger" disabled={busy} onClick={go}>
            {busy ? t("common.processing") : all ? t("sec.sess.others") : t("sec.sess.revoke")}
          </button>
        </div>
      </div>
    </Modal>
  );
}
