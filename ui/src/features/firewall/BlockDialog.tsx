import { useState } from "react";
import { ShieldBan } from "lucide-react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Modal } from "../../ui";
import { revertFor } from "./model";

/** Block one port from the home network, straight from the row of its service. Deletes nothing and can be undone, so no word has to be retyped. */
export default function BlockDialog({ port, name, onClose, onDone }: { port: number; name: string; onClose: () => void; onDone: () => Promise<void> }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const go = async () => {
    setBusy(true);
    setErr("");
    try {
      // The server answers success only when the helper has seen the rule in force.
      await post("/api/firewall/rules", { port, mode: "tailnet", revert_after: revertFor("tailnet") });
      await onDone();
      onClose();
    } catch (e) {
      setErr(errText(e));
      setBusy(false);
    }
  };
  return (
    <Modal title={t("fw.block.title", { port })} onClose={onClose}>
      <div className="stack">
        <p>{t("fw.block.body", { name })}</p>
        <p className="small muted">{t("fw.block.undo")}</p>
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-primary" data-autofocus disabled={busy} onClick={() => void go()}>
            <ShieldBan size={18} aria-hidden="true" />
            {busy ? t("common.processing") : t("fw.add.apply")}
          </button>
        </div>
      </div>
    </Modal>
  );
}
