import { useState } from "react";
import { post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Field, Form, FormEnd, Modal, Send, useReply } from "../../ui";
import { NAME_MAX, NAME_SAID } from "./egressModel";
import type { ProxyServer } from "./serverModel";
import { PasteFields, usePaste } from "./usePaste";

interface Common {
  id: string;
  onClose: () => void;
  onSaved: () => Promise<unknown>;
}

/** Add a server to a pasted connection. The new server is tested first; the existing ones are not disturbed. */
export function AddServer({ id, onClose, onSaved }: Common) {
  const t = useT();
  const p = usePaste();
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    p.said.clear();
    try {
      await post(`/api/egress/${id}/servers`, { op: "add", accounts: p.text, tls: p.tlsChoice });
      await onSaved();
      onClose();
    } catch (e) {
      p.failed(e);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("proxy.sv.add")} onClose={onClose}>
      <Form className="stack" autoComplete="off" onSubmit={() => { if (!busy) void save(); }}>
        <PasteFields p={p} need label={t("proxy.sv.addText")} hint={t("proxy.sv.addHint")} placeholder="trojan://..." busy={busy} />
        {busy && <p className="small" role="status">{t("proxy.edit.testing")}</p>}
        <FormEnd>
          <button type="button" className="btn" disabled={busy} onClick={onClose}>{t("common.cancel")}</button>
          <Send busy={busy}>{t("proxy.sv.addGo")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}

/** Rename a server, or remove it from a pasted connection that has more than one server. */
export function EditServer({ id, server, removable, onClose, onSaved }: Common & { server: ProxyServer; removable: boolean }) {
  const t = useT();
  const [name, setName] = useState(server.name);
  const [busy, setBusy] = useState("");
  const [sure, setSure] = useState(false);
  const said = useReply<"name">({ name: [...NAME_SAID, "err.px.server_name_taken"] });
  const send = async (op: "rename" | "remove") => {
    setBusy(op);
    said.clear();
    try {
      await post(`/api/egress/${id}/servers`, op === "rename" ? { op, server: server.key, name: name.trim() } : { op, server: server.key });
      await onSaved();
      onClose();
    } catch (e) {
      said.fail(e);
      setBusy("");
    }
  };
  return (
    <Modal title={t("proxy.sv.editTitle", { name: server.name })} onClose={onClose}>
      <Form className="stack" autoComplete="off" onSubmit={() => { if (!busy && name.trim() !== server.name) void send("rename"); }}>
        <Field label={t("proxy.sv.name")} hint={t("proxy.sv.nameHint")} reply={said.at("name")}>
          {(fid, d, bad) => <input id={fid} aria-describedby={d} aria-invalid={bad} data-autofocus maxLength={NAME_MAX} placeholder={server.name} value={name} disabled={!!busy} onChange={(ev) => setName(ev.target.value)} />}
        </Field>
        {said.rest && <Alert>{said.rest}</Alert>}
        <FormEnd why={name.trim() === server.name && t("form.clean")} ready={t("form.unsaved")}>
          <button type="button" className="btn" disabled={!!busy} onClick={onClose}>{t("common.cancel")}</button>
          <Send busy={!!busy}>{busy === "rename" ? t("common.processing") : t("proxy.edit.save")}</Send>
        </FormEnd>
        {removable && (
          <div className="stack px-danger">
            {sure && <p className="small">{t("proxy.sv.removeSure")}</p>}
            <div className="row">
              <button type="button" className={`btn btn-sm ${sure ? "btn-danger" : "btn-danger-ghost"}`} disabled={!!busy} onClick={() => (sure ? void send("remove") : setSure(true))}>{busy === "remove" ? t("proxy.edit.testing") : t(sure ? "proxy.sv.removeGo" : "proxy.sv.remove")}</button>
            </div>
          </div>
        )}
      </Form>
    </Modal>
  );
}
