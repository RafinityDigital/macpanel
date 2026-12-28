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
export function VisitorsCard({ rows, busy, onBlock }: { rows: Visitor[]; busy: boolean; onBlock: (v: Visitor) => void }) {
  const t = useT();
  const lv = useListView<Visitor>(rows, (v) => `${v.ip} ${v.sites.join(" ")} ${v.ua} ${country(v.cc ?? "")}`, 5);
  const from = (ip: string) => (isThisMac(ip) ? t("waf.vis.mac") : isTailnet(ip) ? t("waf.vis.tailnet") : "");
  return (
    <Card title={t("waf.vis.title")}>
      <div className="stack">
        <p className="small muted">{t("waf.vis.help")}</p>
        {rows.length === 0 ? <EmptyState kind="start" compact icon={Users} title={t("empty.vis.t")} desc={t("empty.vis.d")} /> : <ListSearch lv={lv} label={t("waf.vis.search")} />}
        {rows.length > 0 && lv.view.rows.length === 0 && <ListEmpty lv={lv} compact />}
        <ul className="list">
          {lv.view.rows.map((v) => (
            <li key={v.ip} className="list-row waf-hit">
              <span className="stack-tight">
                <span className="row">
                  <span className="mono wrap-any">{v.ip}</span>
                  {v.act && <Chip tone={ACTS[v.act].tone}>{t(ACTS[v.act].text)}</Chip>}
                  {from(v.ip) && <Chip tone="mute">{from(v.ip)}</Chip>}
                </span>
                <span className="small muted wrap-any">{t("waf.vis.meta", { sites: v.sites.join(", "), n: v.n.toLocaleString(localeTag()), time: fmtTime(v.last) })}</span>
                {(v.ua || v.cc) && <span className="small muted wrap-any">{[v.cc && country(v.cc), v.ua].filter(Boolean).join(" · ")}</span>}
              </span>
              {!v.act && !isThisMac(v.ip) && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onBlock(v)}>{t("waf.block")}<span className="sr"> {v.ip}</span></button>}
            </li>
          ))}
        </ul>
        <Pager lv={lv} />
      </div>
    </Card>
  );
}
