import { useState } from "react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { Field, Form, FormEnd, Send } from "../../ui";
import { NAME_MAX, slug } from "./egressModel";
import { suggestName } from "./serverModel";
import type { Note } from "./useAct";
import { PasteFields, usePaste } from "./usePaste";

/** Paste an account, a subscription URL or Clash YAML; the panel stores it, starts it and tests it in one go. */
export default function AccountForm({ taken, onClose }: { taken: string[]; onClose: (n?: Note) => void }) {
  const t = useT();
  const p = usePaste();
  const [typed, setTyped] = useState<string | null>(null); // null = not touched yet, follow the name from the pasted text
  const [step, setStep] = useState<"" | "add" | "start">("");
  const name = typed ?? suggestName(p.text);
  const submit = async () => {
    p.said.clear();
    setStep("add");
    const label = name.trim();
    const id = slug(label, taken);
    const shown = label || t("proxy.acc.newOne");
    try {
      await post("/api/egress/sources", { kind: "proxy", id, name: label, accounts: p.text, tls: p.tlsChoice, allow_http: p.plain && p.http });
    } catch (e) {
      p.failed(e);
      setStep("");
      return;
    }
    p.edit("");
    setStep("start");
    try {
      await post(`/api/egress/${id}/start`, {});
      onClose({ tone: "ok", text: t("proxy.acc.saved", { name: shown }) });
    } catch (e) {
      onClose({ tone: "bad", text: `${t("proxy.acc.savedNotUp", { name: shown })}\n${errText(e)}` });
    }
  };

  return (
    <Form className="stack" autoComplete="off" onSubmit={() => { if (!step && p.ok) void submit(); }}>
      <PasteFields p={p} need label={t("proxy.acc.text")} hint={t("proxy.acc.textHint")} placeholder={t("proxy.acc.textPh")} busy={!!step} />
      <Field label={t("proxy.name")} hint={t("proxy.acc.nameHint")} reply={p.said.at("name")}>
        {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} maxLength={NAME_MAX} placeholder={t("proxy.acc.namePh")} value={name} disabled={!!step} onChange={(ev) => setTyped(ev.target.value)} />}
      </Field>
      {step && <p className="small" role="status">{t(`proxy.acc.wait.${step}`)}</p>}
      <FormEnd className="form-end form-end-start" lacks={[!p.ok && t("form.ack")]}>
        <Send busy={!!step}>{step ? t("egress.adding") : t("proxy.acc.go")}</Send>
        <button type="button" className="btn" disabled={!!step} onClick={() => onClose()}>{t("egress.cancel")}</button>
      </FormEnd>
    </Form>
  );
}
