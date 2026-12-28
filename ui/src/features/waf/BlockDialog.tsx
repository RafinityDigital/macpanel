import { useState } from "react";
import { useT } from "../../i18n";
import { Modal } from "../../ui";
import { net64 } from "./model";

/** Blocking can be undone in the IP list, so nothing has to be typed. For IPv6 the range is offered first: one address alone is changed within hours. */
export function BlockDialog({ ip, onBlock, onClose }: { ip: string; onBlock: (what: string) => Promise<boolean>; onClose: () => void }) {
  const t = useT();
  const range = net64(ip);
  const [what, setWhat] = useState(range || ip);
  const [busy, setBusy] = useState(false);
  const choice = (value: string, label: string) => (
    <label className="check"><input type="radio" name="waf-what" checked={what === value} onChange={() => setWhat(value)} /><span className="wrap-any">{label} <span className="mono">{value}</span></span></label>
  );
  return (
    <Modal title={t("waf.block.title", { ip })} onClose={onClose}>
      <div className="stack">
        <p>{t("waf.block.body")}</p>
        {range && (
          <fieldset className="stack-tight waf-what">
            <legend className="small muted">{t("waf.block.v6")}</legend>
            {choice(range, t("waf.block.range"))}
            {choice(ip, t("waf.block.one"))}
          </fieldset>
        )}
        <p className="small muted">{t("waf.block.vpn")}</p>
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-danger" data-autofocus disabled={busy} onClick={() => { setBusy(true); void onBlock(what).finally(onClose); }}>{busy ? t("common.processing") : t("waf.block")}</button>
        </div>
      </div>
    </Modal>
  );
}
