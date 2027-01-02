import { get } from "../../api";
import { useT, type Key } from "../../i18n";
import { State, useLoad } from "../../ui";
import { needs, picksAccess, type Role } from "../roles/model";
import { PickList, type PickItem } from "./PickList";

export interface Access { sites: string[]; dbs: string[] }

/** The body for the server: Admin and Read-only have no sites and databases of their own, and a role without rights for one of the two has nothing to keep there. */
export const roleBody = (id: string, access: Access, role?: Role) => {
  if (!picksAccess(id)) return { role: id };
  const need = needs(role);
  return { role: id, sites: need.sites ? access.sites : [], dbs: need.dbs ? access.dbs : [] };
};
export const sameAccess = (a: Access, b: Access) => [a.sites, a.dbs].map((x) => [...x].sort().join()).join("|") === [b.sites, b.dbs].map((x) => [...x].sort().join()).join("|");
/** An account that could reach nothing at all is a mistake, not a choice. "" = something is chosen; otherwise which of the lists is still empty. */
export const nothingPicked = (id: string, access: Access, role?: Role): "" | "any" | "site" | "db" => {
  const need = needs(role);
  if (!picksAccess(id) || (!need.sites && !need.dbs) || (need.sites && access.sites.length) || (need.dbs && access.dbs.length)) return "";
  return need.sites && need.dbs ? "any" : need.sites ? "site" : "db";
};

/** `isolate` of a site: on, trial (only noted, not refused), off, or no (it cannot be isolated). Not there on an older server. */
type Iso = "on" | "trial" | "off" | "no";
const MARK: Record<Iso, Key> = { on: "", trial: "roles.iso.off", off: "roles.iso.off", no: "roles.iso.no" };
/** The tag says which server a database is on, so a plain name is enough. */
const ENGINE: Record<string, string> = { mariadb: "MariaDB", mysql: "MySQL", pgsql: "PostgreSQL" };

const byName = (a: PickItem, b: PickItem) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id);
const dbItem = (id: string): PickItem => {
  const [engine, ...name] = id.split("/");
  return { id, name: name.join("/"), tag: ENGINE[engine] ?? engine };
};

/** What an account with this role may reach. The database is a separate choice: its name in .env can be changed by whoever may edit that file. */
export function AccessPicker({ value, onChange, role, lacks }: { value: Access; onChange: (a: Access) => void; role?: Role; /** nothing is chosen yet */ lacks: boolean }) {
  const t = useT();
  const q = useLoad(async () => {
    const [s, d] = await Promise.all([
      get<{ sites: { name: string; system: boolean; copy?: object; isolate?: Iso }[] }>("/api/sites"),
      get<{ databases: Record<string, string[]>; system: string[] }>("/api/db").catch(() => null), // no database server: sites can still be chosen
    ]);
    return {
      sites: s.sites.filter((x) => !x.system && !x.copy).map((x) => ({ name: x.name, mark: MARK[x.isolate ?? "on"] })),
      dbs: Object.entries(d?.databases ?? {}).flatMap(([engine, names]) => (names ?? []).filter((n) => !d?.system.includes(n)).map((n) => `${engine}/${n}`)),
    };
  });
  const need = needs(role);
  const which = need.sites && need.dbs ? "any" : need.sites ? "site" : "db";
  // What is chosen but no longer there stays in the list, or it could not be taken away.
  const gone = value.sites.filter((n) => !q.data?.sites.some((s) => s.name === n)).map((name) => ({ name, mark: "" }));
  const sites = [...(q.data?.sites ?? []), ...gone].map((s): PickItem => ({ id: s.name, name: s.name, tag: s.mark && t(s.mark) })).sort(byName);
  const dbs = [...new Set([...(q.data?.dbs ?? []), ...value.dbs])].map(dbItem).sort(byName);
  const unneeded = (why: string) => <p className="small muted">{why}</p>;
  return (
    <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
      {(need.sites || need.dbs) && (
        <div className="stack-tight">
          {/* Only its colour changes: a line that goes away at the first tick would move the list under the pointer. */}
          <p className={`small ${lacks ? "field-err" : "muted"}`}>{t(`roles.pick.need.${which}`)}</p>
          {/* Above both lists, so that they start at the same height. */}
          {need.sites && sites.some((s) => s.tag) && <p className="small muted">{t("roles.iso.d")}</p>}
        </div>
      )}
      <div className={need.sites && need.dbs ? "grid2" : "stack"}>
        {need.sites && <PickList label={t("settings.users.op.sites")} none={t("settings.users.op.emptySites")} items={sites} value={value.sites} onChange={(x) => onChange({ ...value, sites: x })} />}
        {need.dbs && <PickList label={t("settings.users.op.dbs")} none={t("settings.users.op.emptyDbs")} items={dbs} value={value.dbs} onChange={(x) => onChange({ ...value, dbs: x })} />}
      </div>
      {!need.sites && unneeded(t("roles.acc.siteless"))}
      {!need.dbs && unneeded(t("roles.acc.dbless"))}
    </State>
  );
}
