import type { ReactNode } from "react";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { Tag } from "../../ui";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";

/** The databases of one engine. The columns start at the same place in the card of every engine. */
export function DbTable({ names, isSys, sizes, label, actions }: { names: string[]; /** belongs to the server itself, so nothing can be done with it here */ isSys: (name: string) => boolean; /** not known yet, or the engine could not say */ sizes?: Record<string, number>; label: string; actions: (name: string) => ReactNode }) {
  const t = useT();
  const lv = useListView<string>(names, (n) => n);
  return (
    <>
      <ListSearch lv={lv} label={label} hint={t("list.hint")} />
      {lv.view.rows.length === 0 ? <ListEmpty lv={lv} compact /> : (
        <div className="tbl-wrap">
          <table className="tbl tbl-stack db-tbl">
            <thead>
              <tr>
                <th scope="col">{t("db.col.name")}</th>
                <th scope="col">{t("db.col.size")}</th>
                <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
              </tr>
            </thead>
            <tbody>
              {lv.view.rows.map((n) => (
                <tr key={n}>
                  <th scope="row"><span className="mono wrap-any">{n}</span></th>
                  <td data-label={t("db.col.size")} className="mono">{sizes?.[n] != null ? fmtBytes(sizes[n]) : "-"}</td>
                  <td className="cell-end">{isSys(n) ? <Tag>{t("db.system")}</Tag> : <div className="row db-acts">{actions(n)}</div>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Pager lv={lv} />
    </>
  );
}
