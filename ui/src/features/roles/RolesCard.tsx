import { Copy, Eye, Pause, Pencil, Play, Trash2, UserCog } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { Card, Chip, State, Tag, useLoad } from "../../ui";
import { ActionNote } from "../ui/ActionNote";
import { useRefocus } from "../ui/useRefocus";
import { ROLES, roleDesc, roleTitle, userName, type Role } from "./model";
import { CreateRole, openNew, useRoleActions, type Note } from "./RoleDialogs";

// Icons: Pencil, Pause, Play and Trash2 as in the lists of tasks and sites; Eye = only to look at; UserCog = the tab itself.

interface Props { note: Note; say: (n: Note) => void; adding: boolean; setAdding: (on: boolean) => void; onAccount: (name: string) => void }

/** The tab Peran: which roles there are, how many accounts use them, and whether they are on. */
export function RolesCard({ note, say, adding, setAdding, onAccount }: Props) {
  const t = useT();
  const q = useLoad(() => get<{ roles: Role[] }>(ROLES));
  useRefocus();
  const roles = q.data?.roles ?? [];
  const act = useRoleActions({ roles, reload: q.reload, say, onAccount });
  return (
    <Card>
      <ActionNote note={note} />
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} empty={!!q.data && roles.length === 0} emptyState={{ kind: "start", icon: UserCog, title: t("roles.add"), desc: t("roles.help"), action: { label: t("roles.add"), onClick: () => setAdding(true) } }} onRetry={q.reload}>
        <p className="small muted">{t("roles.help")}</p>
        <div className="tbl-wrap">
          <table className="tbl tbl-stack role-tbl">
            <caption className="sr">{t("roles.list")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("settings.users.role")}</th>
                <th scope="col">{t("roles.col.used")}</th>
                <th scope="col">{t("apps.col.status")}</th>
                <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
              </tr>
            </thead>
            <tbody>
              {roles.map((r) => {
                const name = roleTitle(r);
                const sr = <span className="sr"> {name}</span>;
                const href = `#/pengguna/peran/${r.id}`;
                return (
                  <tr key={r.id} className={r.on ? "" : "row-off"}>
                    <th scope="row">
                      <span className="row"><a className="row-link wrap-any" href={href}>{name}</a>{r.fixed && <Tag>{t("roles.builtin")}</Tag>}</span>
                      {roleDesc(r) && <span className="small muted block">{roleDesc(r)}</span>}
                    </th>
                    <td data-label={t("roles.col.used")} title={r.users.map(userName).join(", ") || undefined}>
                      {r.users.length ? t("roles.nUsers", { n: r.users.length }) : t("roles.unused")}
                      {!r.on && r.users.length > 0 && <span className="small muted block nowrap">{t("roles.shut")}</span>}
                    </td>
                    <td data-label={t("apps.col.status")}><Chip tone={r.on ? "ok" : "mute"}>{t(r.on ? "settings.users.active" : "settings.disabled")}</Chip></td>
                    <td className="cell-end">
                      <div className="row db-acts">
                        <a className="btn btn-sm" href={href}>{r.fixed ? <Eye size={16} aria-hidden="true" /> : <Pencil size={16} aria-hidden="true" />} {t(r.fixed ? "roles.view" : "roles.edit")}{sr}</a>
                        {r.id !== "admin" && <button type="button" className="btn btn-sm" onClick={() => act.ask("copy", r)}><Copy size={16} aria-hidden="true" /> {t("roles.copy")}{sr}</button>}
                        {!r.fixed && (
                          <>
                            <button type="button" className="btn btn-sm" aria-disabled={act.busy.has(r.id)} onClick={() => (r.on ? act.ask("disable", r) : act.enable(r))}>
                              {r.on ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />} {t(r.on ? "roles.disable" : "roles.enable")}{sr}
                            </button>
                            <button type="button" className="btn btn-sm btn-danger-ghost" onClick={() => act.ask("remove", r)}><Trash2 size={16} aria-hidden="true" /> {t("roles.remove")}{sr}</button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </State>
      {adding && <CreateRole roles={roles} onClose={() => setAdding(false)} onDone={(id, name) => { setAdding(false); openNew(id, name, say); }} />}
      {act.dialog}
    </Card>
  );
}
