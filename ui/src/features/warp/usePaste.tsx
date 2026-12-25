import { useState } from "react";
import { errText } from "../../api";
import { useT } from "../../i18n";
import { Alert, Field } from "../../ui";
import { asksInsecure, isPlainHttp } from "./serverModel";

/** Pasted accounts with their two consents (http, certificate). Used when adding a connection, replacing it, and adding a server. */
export function usePaste() {
  const [text, setText] = useState("");
  const [http, setHttp] = useState(false);
  const [ask, setAsk] = useState<{ n: string; m: string } | null>(null);
  const [tls, setTls] = useState<"verify" | "insecure">("verify");
  const [err, setErr] = useState("");
  const plain = isPlainHttp(text);
  const edit = (v: string) => {
    setText(v);
    setAsk(null); // a consent only holds for the content it was asked for
    setTls("verify");
    setHttp(false);
    setErr("");
  };
  /** A failure from the server: the certificate question, or an ordinary error. */
  const failed = (e: unknown) => {
    const q = asksInsecure(e);
    if (q) setAsk(q);
    else setErr(errText(e));
  };
  return { text, edit, http, setHttp, ask, tls, setTls, err, setErr, plain, failed, filled: !!text.trim(), ok: !plain || http, tlsChoice: ask ? tls : "ask" };
}

interface Props {
  p: ReturnType<typeof usePaste>;
  label: string;
  hint: string;
  placeholder: string;
  busy: boolean;
}

export function PasteFields({ p, label, hint, placeholder, busy }: Props) {
  const t = useT();
  return (
    <>
      <Field label={label} hint={hint}>
        {(id, d) => <textarea id={id} aria-describedby={d} className="mono px-paste" rows={5} spellCheck={false} autoCapitalize="off" autoCorrect="off" placeholder={placeholder} value={p.text} disabled={busy} onChange={(ev) => p.edit(ev.target.value)} />}
      </Field>
      {p.plain && (
        <div className="alert alert-warn px-ask" role="group" aria-label={t("proxy.acc.httpOk")}>
          <p>{t("proxy.acc.http")}</p>
          <label className="check"><input type="checkbox" checked={p.http} disabled={busy} onChange={(ev) => p.setHttp(ev.target.checked)} /> {t("proxy.acc.httpOk")}</label>
        </div>
      )}
      {p.ask && (
        <div className="alert alert-warn px-ask" role="radiogroup" aria-labelledby="px-ask-t">
          <strong id="px-ask-t" role="alert">{t("proxy.acc.ask", p.ask)}</strong>
          <p className="small">{t("proxy.acc.askWhy")}</p>
          <label className="check"><input type="radio" name="px-tls" checked={p.tls === "verify"} disabled={busy} onChange={() => p.setTls("verify")} /> {t("proxy.acc.verify")}</label>
          <label className="check"><input type="radio" name="px-tls" checked={p.tls === "insecure"} disabled={busy} onChange={() => p.setTls("insecure")} /> {t("proxy.acc.insecure")}</label>
        </div>
      )}
      {p.err && <Alert>{p.err}</Alert>}
    </>
  );
}
