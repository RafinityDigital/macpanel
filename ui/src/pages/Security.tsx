import { useState } from "react";
import { errText, fmtTime, get, getRole, post } from "../api";
import LoginHistoryCard from "../features/security/LoginHistoryCard";
import PanelAccessCard from "../features/security/PanelAccessCard";
import SessionsCard, { Where } from "../features/security/SessionsCard";
import TrustedDevicesCard from "../features/security/TrustedDevicesCard";
import { uaText, type NewLoginRow } from "../features/security/model";
import { Alert, Card, PageHead, useLoad } from "../ui";
import { useT } from "../i18n";

export default function Security() {
  const t = useT();
  const admin = getRole() === "admin";
  return (
    <>
      <PageHead title={t("nav.security")} desc={t("sec.desc")} />
      <div className="stack-l">
        <NewLogins />
        <SessionsCard />
        <LoginHistoryCard />
        <TrustedDevicesCard />
        {admin && <PanelAccessCard />}
      </div>
    </>
  );
}

/** Login dari perangkat atau IP yang belum pernah dipakai (24 jam terakhir). Tidak tampil bila tidak ada. */
function NewLogins() {
  const t = useT();
  const q = useLoad(() => get<{ rows: NewLoginRow[] }>("/api/security/new-logins"));
  const [err, setErr] = useState("");
  const rows = q.data?.rows ?? [];
  if (rows.length === 0) return null;
  const ack = async (id: number) => {
    setErr("");
    try {
      await post("/api/security/new-logins/ack", { id });
      await q.reload();
    } catch (e) {
      setErr(errText(e));
    }
  };
  return (
    <Card title={t("sec.new.title")} className="sec-new">
      <div className="stack">
        <p className="small muted">{t("sec.new.help")}</p>
        {err && <Alert>{err}</Alert>}
        <ul className="list">
          {rows.map((r) => (
            <li key={r.id} className="list-row">
              <span className="stack-tight">
                <span>{r.browser || r.os ? t("sec.new.row", { user: r.user, time: fmtTime(r.at), ua: uaText(r.browser, r.os) }) : t("sec.new.rowNoUa", { user: r.user, time: fmtTime(r.at) })}</span>
                <Where device={r.device} ip={r.ip} />
              </span>
              <button type="button" className="btn btn-sm" onClick={() => void ack(r.id)}>
                {t("sec.new.ack")}
                <span className="sr"> {r.user} {r.ip}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}
