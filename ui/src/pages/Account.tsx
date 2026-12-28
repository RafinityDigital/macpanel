import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { errText, post } from "../api";
import { Alert, Card, Field } from "../ui";
import { useT } from "../i18n";

export default function Account({ forced, onDone }: { forced?: boolean; onDone?: () => void } = {}) {
  const t = useT();
  const [cur, setCur] = useState("");
  const [nw, setNw] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const mismatch = again !== "" && again !== nw;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await post("/api/me/password", { current: cur, new: nw });
      setMsg({ tone: "ok", text: t("settings.acct.pwDone") });
      setCur("");
      setNw("");
      setAgain("");
      onDone?.();
    } catch (x) {
      setMsg({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="stack">
    {!forced && <SecurityLink />}
    <Card title={t("settings.acct.pwTitle")}>
      <form onSubmit={submit} className="stack" autoComplete="off">
        <p className="small muted">{t("settings.acct.pwHelp")}</p>
        <div className="grid2">
          <Field label={t("settings.acct.cur")}>{(id) => <input data-own id={id} type="password" placeholder={t("settings.acct.cur.ph")} value={cur} onChange={(e) => setCur(e.target.value)} autoComplete="current-password" required />}</Field>
          <span />
          <Field label={t("settings.acct.new")} hint={t("settings.acct.new.hint")}>{(id, dd) => <input data-own id={id} aria-describedby={dd} type="password" placeholder={t("settings.acct.new.ph")} value={nw} onChange={(e) => setNw(e.target.value)} autoComplete="new-password" minLength={12} maxLength={256} required />}</Field>
          <Field label={t("settings.acct.again")} hint={mismatch ? t("settings.acct.again.hint") : undefined}>{(id, dd) => <input data-own id={id} aria-describedby={dd} aria-invalid={mismatch} type="password" placeholder={t("settings.acct.again.ph")} value={again} onChange={(e) => setAgain(e.target.value)} autoComplete="new-password" required />}</Field>
        </div>
        {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
        <div className="row-end">
          <button data-own className="btn btn-primary" disabled={busy || !cur || nw.length < 12 || nw !== again}>{busy ? t("settings.saving") : t("settings.acct.pwTitle")}</button>
        </div>
      </form>
    </Card>
    </div>
  );
}


/** Active sessions, sign-in history, and trusted devices moved to the Security page; Profile only links there. */
function SecurityLink() {
  const t = useT();
  return (
    <Card title={t("sec.link.title")}>
      <div className="row sec-link">
        <p className="small muted">{t("sec.link.body")}</p>
        <a className="btn" href="#/keamanan">
          <ShieldCheck size={16} aria-hidden="true" /> {t("sec.link.open")}
        </a>
      </div>
    </Card>
  );
}
