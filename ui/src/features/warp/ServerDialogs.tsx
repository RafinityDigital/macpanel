import { useState } from "react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Field, Modal } from "../../ui";
import { NAME_MAX } from "./egressModel";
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
    p.setErr("");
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
      <form className="stack" autoComplete="off" onSubmit={(ev) => { ev.preventDefault(); if (p.filled && !busy) void save(); }}>
        <PasteFields p={p} label={t("proxy.sv.addText")} hint={t("proxy.sv.addHint")} placeholder="trojan://..." busy={busy} />
        {busy && <p className="small" role="status">{t("proxy.edit.testing")}</p>}
        <div className="row-end">
          <button type="button" className="btn" disabled={busy} onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" disabled={!p.filled || busy}>{t("proxy.sv.addGo")}</button>
        </div>
      </form>
    </Modal>
  );
}

/** Rename a server, or remove it from a pasted connection that has more than one server. */
export function EditServer({ id, server, removable, onClose, onSaved }: Common & { server: ProxyServer; removable: boolean }) {
  const t = useT();
  const [name, setName] = useState(server.name);
  const [busy, setBusy] = useState("");
  const [sure, setSure] = useState(false);
  const [err, setErr] = useState("");
  const send = async (op: "rename" | "remove") => {
    setBusy(op);
    setErr("");
    try {
      await post(`/api/egress/${id}/servers`, op === "rename" ? { op, server: server.key, name: name.trim() } : { op, server: server.key });
      await onSaved();
      onClose();
    } catch (e) {
      setErr(errText(e));
      setBusy("");
    }
  };
  return (
    <Modal title={t("proxy.sv.editTitle", { name: server.name })} onClose={onClose}>
      <form className="stack" autoComplete="off" onSubmit={(ev) => { ev.preventDefault(); if (!busy && name.trim() !== server.name) void send("rename"); }}>
        <Field label={t("proxy.sv.name")} hint={t("proxy.sv.nameHint")}>
          {(fid, d) => <input id={fid} aria-describedby={d} data-autofocus maxLength={NAME_MAX} placeholder={server.name} value={name} disabled={!!busy} onChange={(ev) => setName(ev.target.value)} />}
        </Field>
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" disabled={!!busy} onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" disabled={!!busy || name.trim() === server.name}>{busy === "rename" ? t("common.processing") : t("proxy.edit.save")}</button>
        </div>
        {removable && (
          <div className="stack px-danger">
            {sure && <p className="small">{t("proxy.sv.removeSure")}</p>}
            <div className="row">
              <button type="button" className={`btn btn-sm ${sure ? "btn-danger" : "btn-danger-ghost"}`} disabled={!!busy} onClick={() => (sure ? void send("remove") : setSure(true))}>{busy === "remove" ? t("proxy.edit.testing") : t(sure ? "proxy.sv.removeGo" : "proxy.sv.remove")}</button>
            </div>
          </div>
        )}
      </form>
    </Modal>
  );
}
