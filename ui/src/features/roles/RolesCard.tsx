import { Copy, Eye, Pencil, UserCog } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { Card, Chip, State, Tag, useLoad } from "../../ui";
import { ActionNote } from "../ui/ActionNote";
import { LIST, newRole, ROLES, roleDesc, roleTitle, userName, type Role } from "./model";
import type { Note } from "./RoleDialogs";

// Icons: Pencil as in the list of tasks; Eye = only to look at; UserCog = the tab itself.

/** The tab Peran: which roles there are, how many accounts use them, and whether they are on. Turning off and deleting are on the page of the role. */
export function RolesCard({ note }: { note: Note }) {
  const t = useT();
  const q = useLoad(() => get<{ roles: Role[] }>(ROLES));
  const roles = q.data?.roles ?? [];
  return (
    <Card>
      <ActionNote note={note} />
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} empty={!!q.data && roles.length === 0} emptyState={{ kind: "start", icon: UserCog, title: t("roles.add"), desc: t("roles.help"), action: { label: t("roles.add"), href: newRole() } }} onRetry={q.reload}>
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
                const href = `${LIST}/${r.id}`;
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
                        {r.id !== "admin" && <a className="btn btn-sm" href={newRole(r.id)}><Copy size={16} aria-hidden="true" /> {t("roles.copy")}{sr}</a>}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </State>
    </Card>
  );
}
