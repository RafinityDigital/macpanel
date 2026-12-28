import { useMemo, useState } from "react";
import { Lock } from "lucide-react";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { EmptyState } from "../../ui";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { ProtectButton } from "./ProtectButton";
import { DETECTED_FACETS, SMALL_BYTES, canPick, pickableIds, whyKey, sizeLabel, type ScanRow } from "./model";

const SRC: Record<string, "system.cl.det.srcApple" | "system.cl.det.srcApp" | "system.cl.det.srcOther"> = { apple: "system.cl.det.srcApple", app: "system.cl.det.srcApp", lainnya: "system.cl.det.srcOther" } as const;

interface Props {
  rows: ScanRow[];
  wl: ReadonlySet<string>;
  picked: ReadonlySet<string>;
  busy: boolean;
  toggle: (id: string) => void;
  pick: (ids: string[]) => void;
  onProtect: (id: string, on: boolean) => void;
}

/** Caches of other apps, found automatically. Their selection goes through the one "Review cleanup" button in the same card. */
export function DetectedList({ rows, wl, picked, busy, toggle, pick, onProtect }: Props) {
  const t = useT();
  const [showSmall, setShowSmall] = useState(false);
  const small = rows.filter((r) => r.bytes < SMALL_BYTES);
  const shown = useMemo(() => (showSmall ? rows : rows.filter((r) => r.bytes >= SMALL_BYTES)), [rows, showSmall]);
  const facets = DETECTED_FACETS.map((f) => ({ ...f, label: t(`system.cl.det.f.${f.id}`) }));
  const lv = useListView(shown, (r) => `${r.label} ${r.loc ?? ""} ${r.cls ?? ""} ${r.src ?? ""}`, 8, facets);
  const can = pickableIds(lv.filtered).filter((id) => !wl.has(id));
  return (
    <>
      <p className="small muted">{t("system.cl.det.hint")}</p>
      <FilterTabs lv={lv} label={t("system.cl.det.filter")} />
      <ListSearch lv={lv} label={t("system.cl.det.search")} hint={t("system.cl.det.searchHint")} minItems={9} />
      {small.length > 0 && (
        <label className="check">
          <input data-read type="checkbox" checked={showSmall} onChange={(e) => setShowSmall(e.target.checked)} />
          {t("system.cl.det.showSmall", { n: small.length, size: fmtBytes(small.reduce((a, r) => a + r.bytes, 0)) })}
        </label>
      )}
      {lv.filteredCount === 0 ? (
        lv.searching ? (
          <ListEmpty lv={lv} compact />
        ) : !showSmall && small.length > 0 ? (
          <EmptyState kind="ok" compact title={t("empty.det.small.t")} action={{ label: t("empty.det.small.a", { n: small.length }), onClick: () => setShowSmall(true) }} />
        ) : (
          <EmptyState kind="ok" compact title={t("system.cl.det.none")} />
        )
      ) : (
        <ul className="cgrid">
          {lv.view.rows.map((r) => {
            const prot = wl.has(r.id);
            const locked = !canPick(r) || prot;
            return (
              <li key={r.id} className="crow crow-act">
                <label className={`clean-pick ${locked ? "is-locked" : ""}`}>
                  <input type="checkbox" checked={picked.has(r.id) && !locked} disabled={locked} onChange={() => toggle(r.id)} aria-label={t("system.cl.pick", { label: r.label })} />
                  <span>
                    <span className="clean-name mono">{r.label}</span>
                    <span className="small muted block">
                      {locked && <Lock aria-hidden="true" size={12} />} {t(`system.cl.det.c.${r.cls}`)} · {t(SRC[r.src ?? "lainnya"])} · {r.loc}
                    </span>
                    <span className="small muted block">{t(`system.cl.det.w.${whyKey(r)}`)}</span>
                    {prot && <span className="small block muted">{t("system.cl.protNote")}</span>}
                  </span>
                </label>
                <span className="mono csize">{sizeLabel(r)}</span>
                <ProtectButton label={r.label} on={prot} onToggle={() => onProtect(r.id, !prot)} />
              </li>
            );
          })}
        </ul>
      )}
      <Pager lv={lv} />
      <div className="row">
        <button type="button" className="btn" onClick={() => pick(can)} disabled={busy || can.length === 0}>
          {t("system.cl.det.selFiltered", { n: can.length })}
        </button>
      </div>
    </>
  );
}
