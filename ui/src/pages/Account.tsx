import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { post } from "../api";
import { Alert, Card, Field, Form, FormEnd, Send, unless, useReply } from "../ui";
import { useT } from "../i18n";

export default function Account({ forced, onDone }: { forced?: boolean; onDone?: () => void } = {}) {
  const t = useT();
  const [cur, setCur] = useState("");
  const [nw, setNw] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const said = useReply<"cur" | "nw">({ cur: ["err.auth.current_password_wrong"], nw: ["err.auth.new_password_least_12"] });
  const same = nw !== "" && nw === cur;
  const submit = async () => {
    setBusy(true);
    setDone(false);
    said.clear();
    try {
      await post("/api/me/password", { current: cur, new: nw });
      setDone(true);
      setCur("");
      setNw("");
      setAgain("");
      onDone?.();
    } catch (x) {
      said.fail(x);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="stack">
    {!forced && <SecurityLink />}
    <Card title={t("settings.acct.pwTitle")}>
      <Form onSubmit={submit} className="stack" autoComplete="off">
        <p className="small muted">{t("settings.acct.pwHelp")}</p>
        <div className="grid2">
          <Field label={t("settings.acct.cur")} need={!cur} reply={said.at("cur")}>{(id, dd, bad) => <input data-own id={id} aria-describedby={dd} aria-invalid={bad} type="password" placeholder={t("settings.acct.cur.ph")} value={cur} onChange={(e) => setCur(e.target.value)} autoComplete="current-password" required />}</Field>
          <span />
          <Field label={t("settings.acct.new")} hint={t("settings.acct.new.hint")} need={!nw} err={same ? t("settings.acct.same") : unless(nw, nw.length >= 12, t("settings.acct.short"))} late reply={said.at("nw")}>{(id, dd, bad) => <input data-own id={id} aria-describedby={dd} aria-invalid={bad} type="password" placeholder={t("settings.acct.new.ph")} value={nw} onChange={(e) => setNw(e.target.value)} autoComplete="new-password" maxLength={256} required />}</Field>
          <Field label={t("settings.acct.again")} need={!again} err={unless(again, again === nw, t("settings.acct.again.hint"))} late={nw.startsWith(again)} lack={t("settings.acct.again.lack")}>{(id, dd, bad) => <input data-own id={id} aria-describedby={dd} aria-invalid={bad} type="password" placeholder={t("settings.acct.again.ph")} value={again} onChange={(e) => setAgain(e.target.value)} autoComplete="new-password" required />}</Field>
        </div>
        {done && <Alert tone="ok">{t("settings.acct.pwDone")}</Alert>}
        {said.rest && <Alert>{said.rest}</Alert>}
        <FormEnd>
          <Send data-own busy={busy}>{busy ? t("settings.saving") : t("settings.acct.pwTitle")}</Send>
        </FormEnd>
      </Form>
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
