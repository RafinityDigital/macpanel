import { useState } from "react";
import { useT } from "../../i18n";
import { Modal } from "../../ui";
import { count } from "../analytics/model";
import { checkedFor, ENOUGH, fieldText, fieldToAllow, kindLabel, refused, whereText, type BodyFound, type BodySite } from "./body";

const SHOWN = 5;

/** Before a site starts to refuse: what that would have refused so far. */
export function BlockAsk({ d, onGo, onClose }: { d: BodySite; onGo: () => void; onClose: () => void }) {
  const t = useT();
  const name = d.site.site;
  const list = refused(d.found ?? []);
  return (
    <Modal title={t("body.to.block", { name })} onClose={onClose}>
      <div className="stack">
        {list.length > 0 ? (
          <>
            <p>{t("body.to.list")}</p>
            <ul className="bullets">
              {list.slice(0, SHOWN).map((x) => <li key={`${x.page} ${x.field} ${x.kind}`} className="wrap-any">{t("body.to.item", { kind: kindLabel(x.kind), field: fieldText(x.field), page: x.page, n: count(x.n) })}</li>)}
              {list.length > SHOWN && <li>{t("body.to.rest", { n: list.length - SHOWN })}</li>}
            </ul>
            <p>{t("body.to.mine")}</p>
          </>
        ) : (
          <p>{t(d.found ? "body.to.clear" : "body.to.unread", { time: checkedFor(d.site.logged) })}{d.found && d.site.logged < ENOUGH && ` ${t("body.to.short")}`}</p>
        )}
        <p className="small muted">{t("body.to.number")}</p>
        <div className="row-end">
          <button data-read type="button" className="btn" data-autofocus onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className={`btn ${list.length > 0 ? "btn-danger" : "btn-primary"}`} onClick={onGo}>{t("guard.toBlock")}</button>
        </div>
      </div>
    </Modal>
  );
}

export function OffAsk({ name, onGo, onClose }: { name: string; onGo: () => void; onClose: () => void }) {
  const t = useT();
  return (
    <Modal title={t("body.to.off", { name })} onClose={onClose}>
      <div className="stack">
        <p>{t("body.to.offD")}</p>
        <div className="row-end">
          <button data-read type="button" className="btn" data-autofocus onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-danger" onClick={onGo}>{t("guard.auto.turnOff")}</button>
        </div>
      </div>
    </Modal>
  );
}

/** Says exactly what is no longer checked. The whole page is offered as well, except when that would be the whole site: that is what Off is for. */
export function AllowAsk({ name, x, onGo, onClose }: { name: string; x: BodyFound; onGo: (whole: boolean) => void; onClose: () => void }) {
  const t = useT();
  const [whole, setWhole] = useState(false);
  const where = whereText(x.allow);
  const field = fieldToAllow(x.field);
  const ways = [
    { whole: false, label: t("body.allow.one"), desc: t(field ? "body.allow.oneD" : "body.allow.oneAll", { kind: kindLabel(x.kind), field, where }) },
    ...(x.allow === "/*" ? [] : [{ whole: true, label: t("body.allow.page"), desc: t("body.allow.pageD", { where }) }]),
  ];
  return (
    <Modal title={t("body.allow.t", { name })} onClose={onClose}>
      <div className="stack">
        <fieldset className="stack waf-what">
          <legend className="small muted">{t("body.allow.what")}</legend>
          {ways.map((w) => (
            <label key={String(w.whole)} className="check">
              <input type="radio" name="body-allow" checked={whole === w.whole} onChange={() => setWhole(w.whole)} />
              <span className="wrap-any">{w.label}<span className="small muted block">{w.desc}</span></span>
            </label>
          ))}
        </fieldset>
        <p>{t("body.allow.when")}</p>
        {!whole && <p className="small muted">{t("body.allow.rules", { rules: x.rules.join(", ") })}</p>}
        <div className="row-end">
          <button data-read type="button" className="btn" data-autofocus onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-primary" onClick={() => onGo(whole)}>{t("iso.allow")}</button>
        </div>
      </div>
    </Modal>
  );
}
