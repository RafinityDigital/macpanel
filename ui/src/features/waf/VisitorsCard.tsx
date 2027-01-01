import { Users } from "lucide-react";
import { fmtTime } from "../../api";
import { localeTag, useT } from "../../i18n";
import { Card, Chip, EmptyState } from "../../ui";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { country } from "../analytics/model";
import { isTailnet, isThisMac, type Visitor } from "./model";

// Icon: Users = who came by.

const ACTS = { deny: { tone: "bad", text: "waf.ips.denied" }, allow: { tone: "ok", text: "waf.ips.allowed" }, mixed: { tone: "mute", text: "waf.vis.mixed" } } as const;

/** The addresses that really opened a site in the last 24 hours, so that nobody has to guess which one to block. */
export function VisitorsCard({ rows, busy, onBlock, onAllow }: { rows: Visitor[]; busy: boolean; onBlock: (v: Visitor) => void; onAllow: (ip: string) => void }) {
  const t = useT();
  const lv = useListView<Visitor>(rows, (v) => `${v.ip} ${v.sites.join(" ")} ${v.ua} ${country(v.cc ?? "")}`, 5);
  const from = (ip: string) => (isThisMac(ip) ? t("waf.vis.mac") : isTailnet(ip) ? t("waf.vis.tailnet") : "");
  return (
    <Card title={t("waf.vis.title")}>
      <div className="stack">
        <p className="small muted">{t("waf.vis.help")}</p>
        {rows.length === 0 ? <EmptyState kind="start" compact icon={Users} title={t("empty.vis.t")} desc={t("empty.vis.d")} /> : <ListSearch lv={lv} label={t("waf.vis.search")} />}
        {rows.length > 0 && (lv.view.rows.length === 0 ? <ListEmpty lv={lv} compact /> : (
          <div className="tbl-wrap">
            <table className="tbl tbl-stack waf-tbl">
              <caption className="sr">{t("waf.vis.title")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("waf.k.ip")}</th>
                  <th scope="col">{t("waf.col.sites")}</th>
                  <th scope="col">{t("waf.col.browser")}</th>
                  <th scope="col" className="num">{t("waf.col.requests")}</th>
                  <th scope="col">{t("waf.col.last")}</th>
                  <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                </tr>
              </thead>
              <tbody>
                {lv.view.rows.map((v) => (
                  <tr key={v.ip}>
                    <th scope="row">
                      <span className="mono wrap-any">{v.ip}</span>
                      {(v.act || v.list || from(v.ip)) && <span className="row waf-tags">{v.act ? <Chip tone={ACTS[v.act].tone}>{t(ACTS[v.act].text)}</Chip> : v.list && <Chip tone="bad">{t("waf.rule.list")}</Chip>}{from(v.ip) && <Chip tone="mute">{from(v.ip)}</Chip>}</span>}
                    </th>
                    <td data-label={t("waf.col.sites")} className="wrap-any">{v.sites.join(", ")}</td>
                    <td data-label={t("waf.col.browser")} className="wrap-any">{v.ua || "-"}{v.cc && <span className="small muted block">{country(v.cc)}</span>}</td>
                    <td data-label={t("waf.col.requests")} className="num">{v.n.toLocaleString(localeTag())}</td>
                    <td data-label={t("waf.col.last")}>{fmtTime(v.last)}</td>
                    <td className="cell-end">{!v.act && v.list && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onAllow(v.ip)}>{t("waf.allow")}<span className="sr"> {v.ip}</span></button>}{!v.act && !v.list && !isThisMac(v.ip) && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onBlock(v)}>{t("waf.block")}<span className="sr"> {v.ip}</span></button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
        <Pager lv={lv} />
      </div>
    </Card>
  );
}
