import { useState } from "react";
import { post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Field, Form, FormEnd, Send, useReply } from "../../ui";
import type { Engine } from "./engines";

/** For a password that was changed outside the panel. The server tries it before the panel stores it; the password on the server stays as it is. */
export function SavedPassword({ engine, onSaved }: { engine: Engine; onSaved: () => void }) {
  const t = useT();
  const [pw, setPw] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const said = useReply<"pw">({ pw: ["err.databases.password_refused", "err.common.invalid_password"] });
  const submit = async () => {
    setBusy(true);
    said.clear();
    try {
      await post(`/api/dbroot/${engine}/login`, { password: pw });
      setPw("");
      setShow(false);
      onSaved();
    } catch (x) {
      said.fail(x);
    }
    setBusy(false);
  };
  return (
    <Form className="stack" onSubmit={submit} autoComplete="off">
      <Field label={t("db.login.pw", { account: engine === "pgsql" ? "dev" : "root" })} need={!pw} reply={said.at("pw")} lack={t("login.pw")}>
        {(id, dd, bad) => (
          <div className="inline-form">
            <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" type={show ? "text" : "password"} autoComplete="off" autoCapitalize="none" spellCheck={false} placeholder={t("db.pw.ph")} maxLength={256} value={pw} readOnly={busy} onChange={(e) => setPw(e.target.value)} required />
            <button type="button" className="btn" onClick={() => setShow((v) => !v)} aria-pressed={show}>{t(show ? "settings.users.hide" : "settings.users.show")}</button>
          </div>
        )}
      </Field>
      {said.rest && <Alert>{said.rest}</Alert>}
      <FormEnd>
        <Send busy={busy}>{t(busy ? "db.login.trying" : "db.login.try")}</Send>
      </FormEnd>
    </Form>
  );
}
