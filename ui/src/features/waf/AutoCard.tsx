import { useState } from "react";
import { errMsg } from "../../serverText";
import { useT, type Key } from "../../i18n";
import { Alert, Card, Chip, EmptyState, Field, Modal } from "../../ui";
import { count, country } from "../analytics/model";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { BanDialog } from "./BanDialog";
import type { Act } from "./BlocksCard";
import { HomeRow } from "./HomeRow";
import { LIMITS, signLabel, timeLeft, type Auto, type Ban } from "./guard";

const LIMIT_TEXT: Record<number, Key> = { 10: "guard.auto.l10", 20: "guard.auto.l20", 50: "guard.auto.l50" };

/** Addresses that attack a public site are blocked by themselves, for a while. How that works and who is blocked now are two cards: one is set once, the other is looked at. */
export function AutoCard({ auto, busy, act }: { auto: Auto; busy: boolean; act: Act }) {
  const t = useT();
  const [asking, setAsking] = useState(false);
  const [open, setOpen] = useState<Ban | null>(null);
  const bans = auto.bans;
  const lv = useListView<Ban>(bans, (b) => `${b.ip} ${country(b.cc)} ${signLabel(b.why)} ${b.sites.join(" ")}`, 10);
  const set = (body: { on?: boolean; limit?: number; home?: boolean }, ok: string) => void act("/api/waf/auto", body, ok);
  return (
    <>
      <Card
        title={<span id="waf-auto">{t("guard.auto.title")}</span>}
        action={
          <button type="button" role="switch" aria-checked={auto.on} aria-labelledby="waf-auto" aria-describedby="waf-auto-d" disabled={busy} className={`switch ${auto.on ? "on" : ""}`} onClick={() => (auto.on ? setAsking(true) : set({ on: true }, t("guard.auto.nowOn")))}>
            <span className="switch-knob" />
          </button>
        }
      >
        <p id="waf-auto-d" className="small muted">{t(auto.on ? "guard.auto.on" : "guard.auto.off")}</p>
        {auto.error && <Alert>{t("guard.auto.fail", { why: errMsg(auto.error) })}</Alert>}
        {auto.on && (
          <div className="part auto-limit">
            <Field label={t("guard.auto.limit")} hint={t("guard.auto.counts")}>
              {(id, dd) => (
                <select id={id} aria-describedby={dd} value={auto.limit} disabled={busy} onChange={(e) => set({ limit: Number(e.target.value) }, t("guard.auto.limitSet"))}>
                  {LIMITS.map((n) => <option key={n} value={n}>{t(LIMIT_TEXT[n])}</option>)}
                </select>
              )}
            </Field>
          </div>
        )}
        {auto.on && auto.home && <HomeRow home={auto.home} busy={busy} onSet={(home) => set({ home }, t(home ? "guard.home.nowOn" : "guard.home.nowOff"))} onLook={() => void act("/api/waf/auto/look", {}, t("guard.home.looked"))} />}
        {asking && (
          <Modal title={t("guard.auto.askT")} onClose={() => setAsking(false)}>
            <div className="stack">
              <p>{t("guard.auto.askD")}{bans.length > 0 && ` ${t("guard.auto.askOpen", { n: count(bans.length) })}`}</p>
              <div className="row-end">
                <button data-read type="button" className="btn" data-autofocus onClick={() => setAsking(false)}>{t("common.cancel")}</button>
                <button type="button" className="btn btn-danger" onClick={() => { setAsking(false); set({ on: false }, t("guard.auto.nowOff")); }}>{t("guard.auto.turnOff")}</button>
              </div>
            </div>
          </Modal>
        )}
      </Card>
      {auto.on && (
        <Card title={t("guard.auto.now", { n: count(bans.length) })}>
          {bans.length === 0 ? <EmptyState kind="ok" compact title={t("guard.auto.none.t")} desc={t("guard.auto.none.d")} /> : (
            <div className="stack">
              <ListSearch lv={lv} label={t("waf.hits.search")} />
              {lv.view.rows.length === 0 ? <ListEmpty lv={lv} compact /> : (
                <div className="tbl-wrap">
                  <table className="tbl tbl-stack waf-tbl">
                    <caption className="sr">{t("guard.auto.title")}</caption>
                    <thead>
                      <tr>
                        <th scope="col">{t("waf.k.ip")}</th>
                        <th scope="col">{t("guard.col.why")}</th>
                        <th scope="col">{t("waf.col.sites")}</th>
                        <th scope="col">{t("pub.remaining")}</th>
                        <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                      </tr>
                    </thead>
                    <tbody>
                      {lv.view.rows.map((b) => (
                        <tr key={b.ip}>
                          <th scope="row"><span className="mono wrap-any">{b.ip}</span>{b.cc && <span className="small muted block">{country(b.cc)}</span>}</th>
                          <td data-label={t("guard.col.why")}>{signLabel(b.why)}</td>
                          <td data-label={t("waf.col.sites")} className="wrap-any">{b.sites.join(", ") || "-"}</td>
                          <td data-label={t("pub.remaining")}>{timeLeft(b.until)}{b.again && <span className="block"><Chip tone="warn">{t("guard.auto.again")}</Chip></span>}</td>
                          <td className="cell-end"><button data-read type="button" className="btn btn-sm" onClick={() => setOpen(b)}>{t("ov.svc.manage")}<span className="sr"> {b.ip}</span></button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <Pager lv={lv} />
            </div>
          )}
        </Card>
      )}
      {open && <BanDialog ban={open} act={act} onClose={() => setOpen(null)} />}
    </>
  );
}
