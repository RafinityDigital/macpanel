import { useState } from "react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Field } from "../../ui";
import { addProblem, EMPTY_FORM } from "./egressModel";
import { asksInsecure, isPlainHttp } from "./serverModel";
import type { Note } from "./useAct";

/** Tempel akun, URL langganan, atau YAML Clash; panel menyimpannya, menjalankannya, lalu mengujinya sekaligus. */
export default function AccountForm({ taken, onClose }: { taken: string[]; onClose: (n?: Note) => void }) {
  const t = useT();
  const [id, setId] = useState("");
  const [text, setText] = useState("");
  const [http, setHttp] = useState(false);
  const [ask, setAsk] = useState<{ n: string; m: string } | null>(null);
  const [tls, setTls] = useState<"verify" | "insecure">("verify");
  const [step, setStep] = useState<"" | "add" | "start">("");
  const [err, setErr] = useState("");
  const name = id || "proxy";
  const plain = isPlainHttp(text);
  const problem = addProblem({ ...EMPTY_FORM, id }) ? t("egress.p.id") : taken.includes(name) ? t("vps.p.taken") : "";
  const edit = (v: string) => {
    setText(v);
    setAsk(null); // persetujuan hanya berlaku untuk isi yang ditanyakan
    setTls("verify");
    setHttp(false);
    setErr("");
  };
  const submit = async () => {
    setErr("");
    setStep("add");
    try {
      await post("/api/egress/sources", { kind: "proxy", id: name, accounts: text, tls: ask ? tls : "ask", allow_http: plain && http });
    } catch (e) {
      const q = asksInsecure(e);
      if (q) setAsk(q);
      else setErr(errText(e));
      setStep("");
      return;
    }
    setText("");
    setStep("start");
    try {
      await post(`/api/egress/${name}/start`, {});
      onClose({ tone: "ok", text: t("proxy.acc.saved", { name }) });
    } catch (e) {
      onClose({ tone: "bad", text: `${t("proxy.acc.savedNotUp", { name })}\n${errText(e)}` });
    }
  };

  return (
    <form className="stack" autoComplete="off" onSubmit={(ev) => { ev.preventDefault(); if (!step && !problem && text.trim() && (!plain || http)) void submit(); }}>
      <Field label={t("egress.f.id")} hint={t("egress.f.idHint")}>
        {(fid, d) => <input id={fid} aria-describedby={d} placeholder={t("proxy.acc.idPh")} value={id} disabled={!!step} onChange={(ev) => setId(ev.target.value.trim())} />}
      </Field>
      <Field label={t("proxy.acc.text")} hint={t("proxy.acc.textHint")}>
        {(fid, d) => <textarea id={fid} aria-describedby={d} className="mono px-paste" rows={6} spellCheck={false} autoCapitalize="off" autoCorrect="off" placeholder={t("proxy.acc.textPh")} value={text} disabled={!!step} onChange={(ev) => edit(ev.target.value)} />}
      </Field>
      {plain && (
        <div className="alert alert-warn px-ask" role="group" aria-label={t("proxy.acc.httpOk")}>
          <p>{t("proxy.acc.http")}</p>
          <label className="check"><input type="checkbox" checked={http} disabled={!!step} onChange={(ev) => setHttp(ev.target.checked)} /> {t("proxy.acc.httpOk")}</label>
        </div>
      )}
      {ask && (
        <div className="alert alert-warn px-ask" role="radiogroup" aria-labelledby="px-ask-t">
          <strong id="px-ask-t" role="alert">{t("proxy.acc.ask", ask)}</strong>
          <p className="small">{t("proxy.acc.askWhy")}</p>
          <label className="check"><input type="radio" name="px-tls" checked={tls === "verify"} disabled={!!step} onChange={() => setTls("verify")} /> {t("proxy.acc.verify")}</label>
          <label className="check"><input type="radio" name="px-tls" checked={tls === "insecure"} disabled={!!step} onChange={() => setTls("insecure")} /> {t("proxy.acc.insecure")}</label>
        </div>
      )}
      {id && problem && <p className="small" role="alert">{problem}</p>}
      {!id && problem && <p className="small">{t("proxy.acc.nameNeeded")}</p>}
      {err && <Alert>{err}</Alert>}
      {step && <p className="small" role="status">{t(`proxy.acc.wait.${step}`)}</p>}
      <div className="row">
        <button className="btn btn-primary" disabled={!!step || !!problem || !text.trim() || (plain && !http)}>{step ? t("egress.adding") : t("proxy.acc.go")}</button>
        <button type="button" className="btn" disabled={!!step} onClick={() => onClose()}>{t("egress.cancel")}</button>
      </div>
    </form>
  );
}
