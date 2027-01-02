import { useState } from "react";
import { Lock } from "lucide-react";
import { errText, fmtTime, get, getRole, post } from "../api";
import { useMe } from "../features/profile/avatar";
import LoginHistoryCard from "../features/security/LoginHistoryCard";
import PanelAccessCard from "../features/security/PanelAccessCard";
import SessionsCard, { Where } from "../features/security/SessionsCard";
import TrustedDevicesCard from "../features/security/TrustedDevicesCard";
import { uaText, type NewLoginRow } from "../features/security/model";
import { Alert, Card, EmptyState, PageHead, State, useLoad } from "../ui";
import { useExpire } from "../features/ui/useExpire";
import { useRefocus } from "../features/ui/useRefocus";
import { useT } from "../i18n";
import { mayOpen } from "../role";

export default function Security() {
  const t = useT();
  useRefocus();
  const admin = getRole() === "admin";
  return (
    <>
      <PageHead title={t("nav.security")} desc={t("sec.desc")} />
      <div className="stack-l">
        <NewLogins />
        <SessionsCard />
        <LoginHistoryCard />
        <TrustedDevicesCard />
        {admin ? <PanelAccessCard /> : <Card title={t("sec.pa.title")}><EmptyState kind="off" compact icon={Lock} title={t("sec.pa.adminOnly")} /></Card>}
      </div>
    </>
  );
}

/** Sign-ins from a device or IP that was never used before (last 24 hours). Not shown when there are none. */
function NewLogins() {
  const t = useT();
  const q = useLoad(() => get<{ rows: NewLoginRow[] }>("/api/security/new-logins"));
  const me = useMe().user;
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useExpire(err, () => setErr(""));
  const rows = q.data?.rows ?? [];
  // Unreadable does not mean that there are no new sign-ins.
  if (!q.data && q.error)
    return (
      <Card title={t("sec.new.title")}>
        <State loading={false} error={q.error} onRetry={q.reload}>{null}</State>
      </Card>
    );
  if (rows.length === 0) return null;
  const ack = async (id: number) => {
    setErr("");
    setBusy(true);
    try {
      await post("/api/security/new-logins/ack", { id });
      await q.reload();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  };
  // An admin also sees sign-ins of other accounts: "This was me" and the advice to sign out your own session do not apply to those rows.
  const others = mayOpen("pengguna") && rows.some((r) => r.user !== me);
  return (
    <Card title={t("sec.new.title")} className="sec-new">
      <div className="stack">
        <p className="small muted">{t("sec.new.help")}</p>
        {others && <p className="small muted">{t("sec.new.helpOther")} <a href="#/pengguna">{t("sec.new.openUsers")}</a></p>}
        {err && <Alert>{err}</Alert>}
        <ul className="list">
          {rows.map((r) => (
            <li key={r.id} className="list-row">
              <span className="stack-tight">
                <span>{r.browser || r.os ? t("sec.new.row", { user: r.user, time: fmtTime(r.at), ua: uaText(r.browser, r.os) }) : t("sec.new.rowNoUa", { user: r.user, time: fmtTime(r.at) })}</span>
                <Where device={r.device} ip={r.ip} />
              </span>
              <button data-own type="button" className="btn btn-sm" disabled={busy} onClick={() => void ack(r.id)}>
                {t(r.user === me ? "sec.new.ack" : "sec.new.ackOther")}
                <span className="sr"> {r.user} {r.ip}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}
