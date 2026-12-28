import { useMemo, useRef, useState } from "react";
import { ChevronDown, Eraser, ExternalLink, Lock, Package, RefreshCw, Search, Settings2, Trash2 } from "lucide-react";
import { fmtTime, get } from "../../api";
import { Alert, Card, Chip, EmptyState, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { filterItems } from "../list/paging";
import { CommandRow } from "../ui/CommandRow";
import { useNoteExpire } from "../ui/useExpire";
import { safeHref } from "../updates/model";
import { INV_DEFAULT, INV_FACETS, appHash, invSummary, invText, kindKey, rowAction, updateHash, usedByText, type InvRow } from "./inventory";
import { AutoremoveDialog, RemovePackageDialog } from "./PackageDialogs";

// Icons: Package = Homebrew package, RefreshCw = check again (same as the Updates page), Lock = cannot be removed, Eraser = clean up libraries.

const EMPTY: InvRow[] = [];

/** System > Packages tab: all Homebrew packages (formulas + casks). Removes tools/Mac apps and cleans up orphaned libraries.
 *  CLI equivalents: lab update inventory, lab pkg remove, lab pkg autoremove. */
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
  const [open, setOpen] = useState("");
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const orphans = q.data?.autoremove?.length ?? 0;
  const rows = q.data?.items ?? EMPTY;
  const facets = useMemo(() => INV_FACETS.map((f) => ({ id: f.id, label: t(f.key), test: f.test })), [t]);
  const lv = useListView(rows, invText, 10, facets, { facet: INV_DEFAULT });
  const sum = invSummary(rows);
  // The default filter hides libraries: a search that is empty here may well match in All, so offer that first.
  const elsewhere = lv.filteredCount === 0 && lv.facet !== "all" && lv.q.trim() ? filterItems(rows, lv.q, invText).length : 0;
  // This button reads Homebrew again (?fresh=1); Reload in the top bar only fetches the stored result (30 minutes).
  const recheck = () => {
    fresh.current = true;
    void q.reload();
  };
  const finished = (ok: boolean, text: string) => {
    setNote({ tone: ok ? "ok" : "bad", text });
    recheck();
  };
  const usedBy = (r: InvRow, max?: number) => {
    const ub = usedByText(r, max);
    return (
      <span className="mono small">
        {ub.names.join(", ")}
        {ub.more ? ` ${t("ops.up.more", { n: ub.more })}` : ""}
      </span>
    );
  };
  return (
    <Card
      title={t("system.inv.title")}
      icon={Package}
      action={
        <button data-read type="button" className="btn" onClick={() => !q.loading && recheck()} aria-disabled={q.loading}>
          <RefreshCw size={16} aria-hidden="true" className={q.loading ? "spin" : ""} /> {q.loading ? t("ops.checking") : t("ops.up.recheck")}
        </button>
      }
    >
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} empty={!!q.data && rows.length === 0} emptyState={{ kind: "start", compact: true, icon: Package, title: t("empty.inv.t"), desc: t("empty.inv.d") }} onRetry={q.reload}>
        <p className="small muted">{t("system.inv.hint", { direct: sum.direct, auto: sum.auto, time: fmtTime(q.data?.checked ?? 0) })}</p>
        <div className="row">
          <button type="button" className="btn btn-sm" disabled={orphans === 0} aria-describedby={orphans === 0 ? "inv-ar-off" : undefined} onClick={() => setCleaning(true)}>
            <Eraser size={16} aria-hidden="true" /> {t("system.inv.ar.btn", { n: orphans })}
          </button>
          {orphans === 0 && <span id="inv-ar-off" className="small muted">{t("system.inv.ar.idle")}</span>}
        </div>
        <FilterTabs lv={lv} label={t("system.inv.filter")} />
        <ListSearch lv={lv} label={t("system.inv.search")} hint={t("system.inv.searchHint")} />
        {elsewhere > 0 ? (
          <EmptyState kind="search" compact title={t("system.inv.else.t", { q: lv.q.trim() })} desc={t("system.inv.else.d")} action={{ label: t("system.inv.else.btn", { n: elsewhere }), icon: Search, onClick: () => lv.setFacet("all") }} />
        ) : lv.filteredCount === 0 ? (
          <ListEmpty lv={lv} compact />
        ) : (
          <div className="tbl-wrap">
            <table className="tbl tbl-stack inv-tbl">
              <caption className="sr">{t("system.inv.title")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("system.inv.col.name")}</th>
                  <th scope="col" className="inv-ver">{t("system.inv.col.ver")}</th>
                  <th scope="col" className="inv-used">{t("system.inv.col.usedBy")}</th>
                  <th scope="col" className="inv-act">{t("system.inv.col.action")}</th>
                </tr>
              </thead>
              <tbody>
                {lv.view.rows.map((r) => {
                  const key = `${r.cask ? "c" : "f"}:${r.name}`;
                  const href = safeHref(r.homepage);
                  const act = rowAction(r);
                  // A chip only for what is unusual (held). Things that are rarely needed are in Details.
                  // Mac apps (casks) are not on the Updates page, so they get no link to it; how to do it is in Details.
                  const more = !!href || r.used_by.length > 0 || r.pinned || (r.cask && r.outdated);
                  const shown = more && open === key;
                  const box = `inv-more-${key}`;
                  return (
                    <tr key={key}>
                      <th scope="row" className="inv-name">
                        <span className="inv-head">
                          <span className="mono inv-pkg">{r.name}</span>
                          {r.pinned && <Chip tone="warn">{t("system.inv.held")}</Chip>}
                        </span>
                        {r.desc && <span className="small muted block">{r.desc}</span>}
                        <span className="small muted block">
                          {t(kindKey(r))}
                          {!r.on_request && ` · ${t("system.inv.auto")}`}
                        </span>
                        {shown && (
                          <dl id={box} className="inv-more small">
                            {r.pinned && (
                              <div>
                                <dt>{t("system.inv.held")}</dt>
                                <dd>{t("system.inv.heldWhy")}</dd>
                              </div>
                            )}
                            {r.cask && r.outdated && (
                              <div>
                                <dt>{t("system.inv.caskUp")}</dt>
                                <dd><CommandRow label={t("system.inv.caskUpHow")} cmd={`brew upgrade --cask ${r.name}`} /></dd>
                              </div>
                            )}
                            {r.used_by.length > 0 && (
                              <div>
                                <dt>{t("system.inv.col.usedBy")}</dt>
                                <dd>{usedBy(r, 20)}</dd>
                              </div>
                            )}
                            {href && (
                              <div>
                                <dt>{t("system.inv.home")}</dt>
                                <dd>
                                  <a className="inv-link" href={href} target="_blank" rel="noopener noreferrer">
                                    {href.split("/")[2]} <ExternalLink size={12} aria-hidden="true" />
                                    <span className="sr"> {t("dev.sd.newTab")}</span>
                                  </a>
                                </dd>
                              </div>
                            )}
                          </dl>
                        )}
                      </th>
                      <td data-label={t("system.inv.col.ver")} className="inv-ver">
                        <span className="mono">{r.version || "-"}</span>
                        {r.outdated && r.cask && r.latest && <span className="small muted">{t("system.inv.available", { v: r.latest })}</span>}
                        {r.outdated && !r.cask && (
                          <a className="inv-link" href={updateHash(r)}>
                            {r.latest ? t("system.inv.updateTo", { v: r.latest }) : t("system.inv.update")}
                            <span className="sr"> {r.name}</span>
                          </a>
                        )}
                      </td>
                      <td data-label={t("system.inv.col.usedBy")} className="inv-used">
                        {r.used_by.length > 0 ? usedBy(r) : <span className="muted">-</span>}
                      </td>
                      <td data-label={t("system.inv.col.action")} className="cell-act">
                        <div className="row inv-acts">
                          {act.type === "remove" ? (
                            <button type="button" className="btn btn-sm btn-danger-ghost" onClick={() => setRemoving(r)}>
                              <Trash2 size={16} aria-hidden="true" /> {t("system.inv.rm")}
                              <span className="sr"> {r.name}</span>
                            </button>
                          ) : act.type === "manage" ? (
                            <a className="btn btn-sm" href={appHash(act.id)}>
                              <Settings2 size={16} aria-hidden="true" /> {t("system.inv.manage")}
                              <span className="sr"> {r.name}</span>
                            </a>
                          ) : (
                            <span className="small muted inv-lock">
                              <Lock size={14} aria-hidden="true" /> <span>{t(act.key)}</span>
                            </span>
                          )}
                          {more && (
                            <button data-read type="button" className="btn btn-sm px-toggle" aria-expanded={shown} aria-controls={shown ? box : undefined} aria-label={t("proxy.detailAria", { name: r.name })} onClick={() => setOpen(shown ? "" : key)}>
                              {t("proxy.detail")}
                              <ChevronDown size={16} aria-hidden="true" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <Pager lv={lv} />
      </State>
      {removing && <RemovePackageDialog row={removing} onClose={() => setRemoving(null)} onDone={(ok) => finished(ok, t(ok ? "system.inv.rm.done" : "system.inv.rm.failed", { name: removing.name }))} />}
      {cleaning && <AutoremoveDialog onClose={() => setCleaning(false)} onDone={(ok) => finished(ok, t(ok ? "system.inv.ar.done" : "system.inv.ar.failed"))} />}
    </Card>
  );
}
