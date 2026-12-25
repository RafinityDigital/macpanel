import { useState } from "react";
import { post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Field, Modal } from "../../ui";
import UpstreamFields from "./UpstreamFields";
import { addProblem, EMPTY_FORM, NAME_MAX, type AddForm, type EgressSource } from "./egressModel";
import { sourceName } from "./proxyModel";
import { PasteFields, usePaste } from "./usePaste";

interface Props {
  s: EgressSource;
  /** The system proxy is on through this connection. */
  carrying: boolean;
  onClose: () => void;
  onSaved: () => Promise<unknown>;
}

/** Change the name or the contents of a connection. Stored secrets are never sent to the browser, so their fields are empty, and empty means unchanged. */
export default function EditConnection({ s, carrying, onClose, onSaved }: Props) {
  const t = useT();
  const p = usePaste();
  const [name, setName] = useState(s.label ?? "");
  const start: AddForm = { ...EMPTY_FORM, kind: "custom", scheme: s.scheme ?? "http", host: s.host ?? "", up_port: String(s.up_port ?? "") };
  const [form, setForm] = useState(start);
  const [noLogin, setNoLogin] = useState(false);
  const [busy, setBusy] = useState(false);
  const custom = s.kind === "custom";
  const renamed = name.trim() !== (s.label ?? "");
  const moved = custom && (form.scheme !== start.scheme || form.host !== start.host || form.up_port !== start.up_port);
  const changed = moved || (custom && (noLogin || !!form.user || !!form.password));
  const problem = changed ? addProblem(noLogin ? { ...form, user: "", password: "" } : form) : "";
  const again = moved && !!s.login && !noLogin && !form.user;
  const ok = (renamed || p.filled || changed) && !problem && !again && p.ok;

  const save = async () => {
    setBusy(true);
    p.setErr("");
    const body: Record<string, unknown> = {};
    if (renamed) body.name = name.trim();
    if (p.filled) Object.assign(body, { accounts: p.text, tls: p.tlsChoice, allow_http: p.plain && p.http });
    if (changed) Object.assign(body, { scheme: form.scheme, host: form.host, up_port: Number(form.up_port) }, noLogin ? { no_login: true } : form.user ? { user: form.user, password: form.password } : {});
    try {
      await post(`/api/egress/${s.id}/edit`, body);
      await onSaved();
      onClose();
    } catch (e) {
      p.failed(e);
      setBusy(false);
    }
  };

  return (
    <Modal title={t("proxy.edit.title", { name: sourceName(s) })} onClose={onClose}>
      <form className="stack" autoComplete="off" onSubmit={(ev) => { ev.preventDefault(); if (ok && !busy) void save(); }}>
        <Field label={t("proxy.name")}>
          {(id) => <input id={id} data-autofocus maxLength={NAME_MAX} placeholder={s.kind === "tor" ? "Tor" : s.id} value={name} disabled={busy} onChange={(ev) => setName(ev.target.value)} />}
        </Field>
        {s.kind === "proxy" && <PasteFields p={p} label={t(s.mode === "sub" ? "proxy.edit.sub" : "proxy.edit.links")} hint={t("proxy.edit.keepHint")} placeholder={t("proxy.edit.keep")} busy={busy} />}
        {custom && (
          <>
            <UpstreamFields form={form} set={(k, v) => setForm((f) => ({ ...f, [k]: v }))} keepLogin={s.login} noLogin={noLogin} />
            {s.login && <label className="check"><input type="checkbox" checked={noLogin} disabled={busy} onChange={(ev) => setNoLogin(ev.target.checked)} /> {t("proxy.edit.noLogin")}</label>}
            {again && <p className="small" role="alert">{t("proxy.edit.again")}</p>}
            {problem && <p className="small" role="alert">{t(`egress.p.${problem}`)}</p>}
            {p.err && <Alert>{p.err}</Alert>}
          </>
        )}
        {s.kind === "tor" && p.err && <Alert>{p.err}</Alert>}
        {s.kind !== "tor" && <p className="small muted">{t(carrying ? "proxy.edit.safeOn" : "proxy.edit.safe")}</p>}
        {busy && <p className="small" role="status">{t(p.filled || changed ? "proxy.edit.testing" : "common.processing")}</p>}
        <div className="row-end">
          <button type="button" className="btn" disabled={busy} onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" disabled={!ok || busy}>{t("proxy.edit.save")}</button>
        </div>
      </form>
    </Modal>
  );
}
