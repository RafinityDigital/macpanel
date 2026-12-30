import { useState } from "react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Field } from "../../ui";
import type { Engine } from "./engines";

/** For a password that was changed outside the panel. The server tries it before the panel stores it; the password on the server stays as it is. */
export function SavedPassword({ engine, onSaved }: { engine: Engine; onSaved: () => void }) {
  const t = useT();
  const [pw, setPw] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      await post(`/api/dbroot/${engine}/login`, { password: pw });
      setPw("");
      setShow(false);
      onSaved();
    } catch (x) {
      setErr(errText(x));
    }
    setBusy(false);
  };
  return (
    <form className="stack" onSubmit={submit} autoComplete="off">
      <Field label={t("db.login.pw", { account: engine === "pgsql" ? "dev" : "root" })}>
        {(id) => (
          <div className="inline-form">
            <input id={id} className="mono" type={show ? "text" : "password"} autoComplete="off" autoCapitalize="none" spellCheck={false} placeholder={t("db.pw.ph")} maxLength={256} value={pw} readOnly={busy} onChange={(e) => setPw(e.target.value)} required />
            <button type="button" className="btn" onClick={() => setShow((v) => !v)} aria-pressed={show}>{t(show ? "settings.users.hide" : "settings.users.show")}</button>
          </div>
        )}
      </Field>
      {err && <Alert>{err}</Alert>}
      <div className="row-end">
        <button className="btn btn-primary" disabled={busy || !pw}>{t(busy ? "db.login.trying" : "db.login.try")}</button>
      </div>
    </form>
  );
}
