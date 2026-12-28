import { useState } from "react";
import { useT } from "../../i18n";
import { Modal } from "../../ui";
import { net64 } from "./model";

/** Blocking can be undone in the list, so nothing has to be typed. For IPv6 the range is offered first: one address alone is changed within hours. */
export function BlockDialog({ ip, sites, kept, onBlock, onClose }: { ip: string; sites: readonly string[]; /** sites that let it in by an entry of their own */ kept: readonly string[]; onBlock: (what: string, sites: readonly string[]) => Promise<boolean>; onClose: () => void }) {
  const t = useT();
  const range = net64(ip);
  const [what, setWhat] = useState(range || ip);
  const [only, setOnly] = useState(false);
  const [busy, setBusy] = useState(false);
  const names = sites.join(", ");
  return (
    <Modal title={t("waf.block.title", { ip })} onClose={onClose}>
      <div className="stack">
        <p>{t(only ? "waf.block.bodySites" : kept.length ? "waf.block.bodyBut" : "waf.block.body", { names: only ? names : kept.join(", ") })}</p>
        {range && (
          <fieldset className="stack-tight waf-what">
            <legend className="small muted">{t("waf.block.v6")}</legend>
            {([[range, "waf.block.range"], [ip, "waf.block.one"]] as const).map(([value, label]) => (
              <label key={value} className="check"><input type="radio" name="waf-what" checked={what === value} onChange={() => setWhat(value)} /><span className="wrap-any">{t(label)} <span className="mono">{value}</span></span></label>
            ))}
          </fieldset>
        )}
        {names && (
          <fieldset className="stack-tight waf-what">
            <legend className="small muted">{t("waf.where")}</legend>
            <label className="check"><input type="radio" name="waf-where" checked={!only} onChange={() => setOnly(false)} /><span>{t("an.allSites")}</span></label>
            <label className="check"><input type="radio" name="waf-where" checked={only} onChange={() => setOnly(true)} /><span className="wrap-any">{t("waf.where.only", { names })}</span></label>
          </fieldset>
        )}
        <p className="small muted">{t("waf.block.vpn")}</p>
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-danger" data-autofocus disabled={busy} onClick={() => { setBusy(true); void onBlock(what, only ? sites : []).finally(onClose); }}>{busy ? t("common.processing") : t("waf.block")}</button>
        </div>
      </div>
    </Modal>
  );
}
