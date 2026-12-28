import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { Alert, Card, Chip, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { deviceLabel } from "./model";
import { useExpire } from "../ui/useExpire";

interface Device {
  id: number;
  label: string;
  created: number;
  last_used: number;
  expires: number;
  current: boolean;
}

/** Trusted devices (moved here from the Profile page; the API is still /api/me/devices). */
export default function TrustedDevicesCard() {
  const t = useT();
  const q = useLoad(() => get<{ devices: Device[]; days: number }>("/api/me/devices"));
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  const [busy, setBusy] = useState(false);
  const revoke = async (body: { id?: number; all?: boolean }) => {
    setErr("");
    setBusy(true);
    try {
      await post("/api/me/devices/revoke", body);
      await q.reload();
    } catch (x) {
      setErr(errText(x));
    } finally {
      setBusy(false);
    }
  };
  const list = q.data?.devices ?? [];
  return (
    <Card title={t("settings.dev.title")} action={list.length > 1 ? <button data-own type="button" className="btn" disabled={busy} onClick={() => void revoke({ all: true })}>{t("settings.dev.revokeAll")}</button> : undefined}>
      <div className="stack">
        <p className="small muted">{t("settings.dev.help", { days: q.data?.days ?? 30 })}</p>
        {err && <Alert tone="bad">{err}</Alert>}
        <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload} empty={!!q.data && list.length === 0} emptyState={{ kind: "start", compact: true, icon: ShieldCheck, title: t("empty.trust.t"), desc: t("empty.trust.d") }}>
          <ul className="list">
            {list.map((d) => (
              <li key={d.id} className="list-row">
                <span className="stack-tight">
                  <span className="sec-name">
                    {deviceLabel(d.label)}
                    {d.current && <Chip tone="info">{t("sec.thisDevice")}</Chip>}
                  </span>
                  <span className="small muted">{t("settings.dev.times", { used: fmtTime(d.last_used), until: fmtTime(d.expires) })}</span>
                </span>
                <button data-own type="button" className="btn btn-sm" disabled={busy} onClick={() => void revoke({ id: d.id })}>
                  {t("settings.revoke")}
                  <span className="sr"> {deviceLabel(d.label)}</span>
                </button>
              </li>
            ))}
          </ul>
        </State>
      </div>
    </Card>
  );
}
