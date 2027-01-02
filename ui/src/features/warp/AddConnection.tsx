import { useState } from "react";
import { post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Field, Form, FormEnd, Send, useReply } from "../../ui";
import { focusIn } from "../ui/useStep";
import AccountForm from "./AccountForm";
import UpstreamFields, { UPSTREAM_SAID } from "./UpstreamFields";
import { WarpInstall } from "./WarpDetail";
import { addBody, EMPTY_FORM, NAME_MAX, NAME_SAID, type AddForm, type EgressStatus } from "./egressModel";
import type { WarpStatus } from "./model";
import { useAct, type Note } from "./useAct";

interface Props {
  w: WarpStatus;
  e: EgressStatus;
  reload: () => Promise<unknown>;
  onClose: (n?: Note) => void;
}

type Kind = AddForm["kind"] | "warp" | "proxy";

/** One place to add a connection of any type, including installing WARP when it is not there yet. */
export default function AddConnection({ w, e, reload, onClose }: Props) {
  const t = useT();
  const { busy, note, act } = useAct(reload);
  const [kind, setKind] = useState<Kind>("proxy");
  const [form, setForm] = useState<AddForm>(EMPTY_FORM);
  const said = useReply<"name" | "host" | "user">({ name: NAME_SAID, ...(kind === "custom" && UPSTREAM_SAID) });
  const taken = e.sources.map((s) => s.id);
  const set = (k: keyof AddForm, v: string) => setForm((f) => ({ ...f, [k]: v }));
  const submit = async () => {
    const body = addBody(form, taken);
    said.clear();
    setForm((f) => ({ ...f, password: "" }));
    if (await act("add", () => post("/api/egress/sources", body), "", said.fail)) onClose({ tone: "ok", text: t("egress.added") });
  };

  return (
    <div className="stack px-add">
      <Field label={t("egress.f.kind")}>
        {(id) => (
          <select id={id} ref={focusIn} value={kind} disabled={!!busy} onChange={(ev) => {
            const k = ev.target.value as Kind;
            said.clear();
            setKind(k);
            setForm({ ...EMPTY_FORM, kind: k === "custom" ? "custom" : "tor" });
          }}>
            <option value="proxy">{t("egress.k.proxy")}</option>
            {!e.sources.some((s) => s.kind === "tor") && <option value="tor">{t("egress.k.tor")}</option>}
            <option value="custom">{t("egress.k.custom")}</option>
            {!w.installed && <option value="warp">{t("egress.k.warp")}</option>}
          </select>
        )}
      </Field>
      {kind === "warp" ? (
        <WarpInstall reload={reload} onClose={onClose} />
      ) : kind === "proxy" ? (
        <AccountForm taken={taken} onClose={onClose} />
      ) : (
        <Form className="stack" autoComplete="off" onSubmit={() => { if (!busy) void submit(); }}>
          <Field label={t("proxy.name")} reply={said.at("name")}>
            {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} maxLength={NAME_MAX} placeholder={kind === "tor" ? "Tor" : form.host || t("proxy.namePh")} value={form.name} onChange={(ev) => set("name", ev.target.value)} />}
          </Field>
          {kind === "custom" && <UpstreamFields form={form} set={set} said={said.at} />}
          {kind === "custom" && <p className="small muted">{t("proxy.freeNote")}</p>}
          {kind === "tor" && <p className="small muted">{t("egress.tor.how")}</p>}
          {note && <Alert tone={note.tone}>{note.text}</Alert>}
          <FormEnd className="form-end form-end-start">
            <Send busy={!!busy}>{busy ? t("egress.adding") : t("egress.addGo")}</Send>
            <button type="button" className="btn" disabled={!!busy} onClick={() => onClose()}>{t("egress.cancel")}</button>
          </FormEnd>
        </Form>
      )}
    </div>
  );
}
