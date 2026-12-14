import { useMemo, useRef } from "react";
import { ExternalLink, RotateCw } from "lucide-react";
import { fmtTime, get } from "../../api";
import { Card, Chip, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { FilterTabs, ListSearch, Pager, useListView } from "../list/ListTools";
import { safeHref } from "../updates/model";
import { INV_KINDS, invSummary, invText, usedByText, type InvRow } from "./inventory";

/** Tab Sistem > Terpasang: semua paket Homebrew (formula + cask), hanya baca. Padanan CLI: lab update inventory. */
export default function InventorySection() {
  const t = useT();
  const fresh = useRef(false);
  const q = useLoad(() => {
    const f = fresh.current;
    fresh.current = false;
    return get<{ items: InvRow[]; checked: number }>(f ? "/api/updates/inventory?fresh=1" : "/api/updates/inventory");
  });
  const rows = useMemo(() => q.data?.items ?? [], [q.data]);
  const facets = useMemo(
    () => [
      ...INV_KINDS.map((k) => ({ id: k, label: t(`system.inv.k.${k}`), test: (r: InvRow) => r.kind === k })),
      { id: "outdated", label: t("system.inv.f.outdated"), test: (r: InvRow) => r.outdated },
      { id: "pinned", label: t("system.inv.f.pinned"), test: (r: InvRow) => r.pinned },
    ],
    [t],
  );
  const lv = useListView(rows, invText, 25, facets);
  const sum = invSummary(rows);
  const reload = () => {
    fresh.current = true;
    void q.reload();
  };
  return (
    <Card
      title={t("system.inv.title")}
      action={
        <button className="btn" onClick={reload} disabled={q.loading}>
          <RotateCw size={16} aria-hidden="true" className={q.loading ? "spin" : ""} /> {t("system.inv.reload")}
        </button>
      }
    >
      <State loading={q.loading && !q.data} error={q.error} empty={!!q.data && rows.length === 0} emptyText={t("system.inv.empty")} onRetry={q.reload}>
        <p className="small muted">{t("system.inv.hint", { total: sum.total, outdated: sum.outdated, pinned: sum.pinned, auto: sum.auto })}</p>
        <FilterTabs lv={lv} label={t("system.inv.filter")} />
        <ListSearch lv={lv} label={t("system.inv.search")} hint={t("system.inv.searchHint")} />
        {lv.filteredCount === 0 ? (
          <p className="muted">{t("ops.up.noneMatch")}</p>
        ) : (
          <div className="tbl-wrap">
            <table className="tbl tbl-stack">
              <caption className="sr">{t("system.inv.title")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("system.inv.col.name")}</th>
                  <th scope="col">{t("system.inv.col.ver")}</th>
                  <th scope="col">{t("system.inv.col.kind")}</th>
                  <th scope="col">{t("system.inv.col.status")}</th>
                  <th scope="col">{t("system.inv.col.usedBy")}</th>
                </tr>
              </thead>
              <tbody>
                {lv.view.rows.map((r) => {
                  const ub = usedByText(r);
                  const href = safeHref(r.homepage);
                  return (
                    <tr key={`${r.cask ? "c" : "f"}:${r.name}`}>
                      <td data-label={t("system.inv.col.name")}>
                        <span className="mono">{r.name}</span>
                        {r.desc && <span className="small muted block">{r.desc}</span>}
                        {href && (
                          <a className="small row-link" href={href} target="_blank" rel="noopener noreferrer">
                            {t("system.inv.home")} <ExternalLink size={12} aria-hidden="true" />
                            <span className="sr"> {r.name}</span>
                          </a>
                        )}
                      </td>
                      <td data-label={t("system.inv.col.ver")} className="mono">
                        {r.version}
                        {r.outdated && r.latest && <span className="small muted block">{t("system.inv.latest", { v: r.latest })}</span>}
                      </td>
                      <td data-label={t("system.inv.col.kind")}>{t(`system.inv.k.${r.kind}`)}{r.cask ? ` · ${t("system.inv.cask")}` : r.service ? ` · ${t("system.inv.service")}` : ""}</td>
                      <td data-label={t("system.inv.col.status")}>
                        <div className="row">
                          {r.outdated ? (
                            <a className="row-link" href="#/pembaruan">
                              <Chip tone="warn">{t("system.inv.outdated")}</Chip>
                            </a>
                          ) : (
                            <Chip tone="ok">{t("system.inv.current")}</Chip>
                          )}
                          {r.pinned && (
                            <span title={t("ops.up.pinExplain")}>
                              <Chip tone="warn">{t("ops.up.pin")}</Chip>
                            </span>
                          )}
                          <Chip tone="mute">{r.on_request ? t("system.inv.onRequest") : t("system.inv.auto")}</Chip>
                        </div>
                      </td>
                      <td data-label={t("system.inv.col.usedBy")}>
                        {ub.names.length ? (
                          <span className="mono small">
                            {ub.names.join(", ")}
                            {ub.more ? ` ${t("ops.up.more", { n: ub.more })}` : ""}
                          </span>
                        ) : (
                          <span className="muted">-</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <Pager lv={lv} />
        {q.data && <p className="small muted">{t("system.inv.foot", { time: fmtTime(q.data.checked) })}</p>}
      </State>
    </Card>
  );
}
