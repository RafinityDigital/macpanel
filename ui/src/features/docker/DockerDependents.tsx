import { Box, Globe, Layers } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { EmptyState, State, useLoad } from "../../ui";
import { Pager, useListView } from "../list/ListTools";

export interface Dependent { name: string; kind: "project" | "container"; running: number; sites: string[] }
export interface Dependents { running: number; items: Dependent[] }

/** 5 rows per page: the dialog does not grow downward even with dozens of containers. */
export const DEP_PAGE = 5;

/** Content of the "Stop Docker" dialog: what stops along with it. Read-only; a failed read does not block stopping. */
export default function DockerDependents() {
  const t = useT();
  const q = useLoad(() => get<Dependents>("/api/docker/dependents"));
  // The shape of the answer does not fit (another server/old version): treat it as unreadable, do not show "undefined".
  const valid = !!q.data && Array.isArray(q.data.items) && Number.isFinite(q.data.running);
  const items = valid ? q.data!.items : [];
  const lv = useListView(items, (d) => `${d.name} ${d.sites.join(" ")}`, DEP_PAGE);
  return (
    <div className="dep" aria-live="polite">
      <State loading={q.loading && !q.data} error="" skeleton="rows">
        {q.error || (q.data && !valid) ? (
          <p className="small muted">{t("dep.unknown")}</p>
        ) : !q.data || q.data.running === 0 ? (
          <EmptyState kind="ok" compact title={t("dep.none")} />
        ) : (
          <>
            <p className="small">{t("dep.intro", { n: q.data.running })}</p>
            <ul className="dep-list">
              {lv.view.rows.map((d) => (
                <li key={`${d.kind}:${d.name}`} className="dep-row">
                  {d.kind === "project" ? <Layers size={16} aria-hidden="true" /> : <Box size={16} aria-hidden="true" />}
                  <span className="dep-name">
                    <strong>{d.name}</strong>
                    <span className="small muted">{t(d.kind === "project" ? "dep.project" : "dep.container", { n: d.running })}</span>
                  </span>
                  {d.sites.length > 0 && (
                    <span className="dep-sites small">
                      <Globe size={14} aria-hidden="true" /> {d.sites.join(", ")}
                    </span>
                  )}
                </li>
              ))}
            </ul>
            <Pager lv={lv} />
            <p className="small muted">{t("dep.after")}</p>
          </>
        )}
      </State>
    </div>
  );
}
