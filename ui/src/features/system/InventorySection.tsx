import { useMemo, useRef, useState } from "react";
import { Eraser, ExternalLink, Lock, Package, RotateCw, Settings2, Trash2 } from "lucide-react";
import { fmtTime, get } from "../../api";
import { Card, Chip, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { safeHref } from "../updates/model";
import { INV_KINDS, invSummary, invText, rowAction, usedByText, type InvRow } from "./inventory";
import { AutoremoveDialog, RemovePackageDialog } from "./PackageDialogs";

/** Tab Sistem > Terpasang: semua paket Homebrew (formula + cask). Hapus alat/aplikasi Mac dan bersihkan pustaka yatim.
 *  Padanan CLI: lab update inventory, lab pkg remove, lab pkg autoremove. */
export default function InventorySection() {
  const t = useT();
  const fresh = useRef(false);
  const q = useLoad(() => {
    const f = fresh.current;
    fresh.current = false;
    return get<{ items: InvRow[]; checked: number; autoremove?: string[] }>(f ? "/api/updates/inventory?fresh=1" : "/api/updates/inventory");
  });
  const [removing, setRemoving] = useState<InvRow | null>(null);
  const [cleaning, setCleaning] = useState(false);
  const orphans = q.data?.autoremove?.length ?? 0;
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
      icon={Package}
      action={
        <button className="btn" onClick={reload} disabled={q.loading}>
          <RotateCw size={16} aria-hidden="true" className={q.loading ? "spin" : ""} /> {t("system.inv.reload")}
        </button>
      }
    >
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} empty={!!q.data && rows.length === 0} emptyState={{ kind: "start", compact: true, icon: Package, title: t("empty.inv.t"), desc: t("empty.inv.d") }} onRetry={q.reload}>
        <p className="small muted">{t("system.inv.hint", { total: sum.total, outdated: sum.outdated, pinned: sum.pinned, auto: sum.auto })}</p>
        {orphans > 0 && (
          <div className="row">
            <button className="btn btn-sm" onClick={() => setCleaning(true)}>
              <Eraser size={16} aria-hidden="true" /> {t("system.inv.ar.btn", { n: orphans })}
            </button>
          </div>
        )}
        <FilterTabs lv={lv} label={t("system.inv.filter")} />
        <ListSearch lv={lv} label={t("system.inv.search")} hint={t("system.inv.searchHint")} />
        {lv.filteredCount === 0 ? (
          <ListEmpty lv={lv} />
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
                  <th scope="col">{t("system.inv.col.action")}</th>
                </tr>
              </thead>
              <tbody>
                {lv.view.rows.map((r) => {
                  const ub = usedByText(r);
                  const href = safeHref(r.homepage);
                  const act = rowAction(r);
                  return (
                    <tr key={`${r.cask ? "c" : "f"}:${r.name}`}>
                      <th scope="row" className="inv-name">
                        <span className="mono inv-pkg">{r.name}</span>
                        {r.desc && <span className="small muted block">{r.desc}</span>}
                        {href && (
                          <a className="small inv-home" href={href} target="_blank" rel="noopener noreferrer">
                            {t("system.inv.home")} <ExternalLink size={12} aria-hidden="true" />
                            <span className="sr"> {r.name}</span>
                          </a>
                        )}
                      </th>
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
                      <td data-label={t("system.inv.col.action")} className="cell-act">
                        {act.type === "remove" ? (
                          <button className="btn btn-sm btn-danger-ghost" onClick={() => setRemoving(r)}>
                            <Trash2 size={16} aria-hidden="true" /> {t("system.inv.rm")}
                            <span className="sr"> {r.name}</span>
                          </button>
                        ) : act.type === "manage" ? (
                          <a className="btn btn-sm" href="#/aplikasi">
                            <Settings2 size={16} aria-hidden="true" /> {t("system.inv.manage")}
                            <span className="sr"> {r.name}</span>
                          </a>
                        ) : (
                          <span className="small muted with-icon">
                            <Lock size={14} aria-hidden="true" /> {t(act.key)}
                          </span>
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
      {removing && <RemovePackageDialog row={removing} onClose={() => setRemoving(null)} onDone={reload} />}
      {cleaning && <AutoremoveDialog onClose={() => setCleaning(false)} onDone={reload} />}
    </Card>
  );
}
