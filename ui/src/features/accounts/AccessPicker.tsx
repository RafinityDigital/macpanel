import { get } from "../../api";
import { useT, type Key } from "../../i18n";
import { State, Tag, useLoad } from "../../ui";
import { needs, picksAccess, type Role } from "../roles/model";

export interface Access { sites: string[]; dbs: string[] }

/** The body for the server: Admin and Read-only have no sites and databases of their own, and a role without rights for one of the two has nothing to keep there. */
export const roleBody = (id: string, access: Access, role?: Role) => {
  if (!picksAccess(id)) return { role: id };
  const need = needs(role);
  return { role: id, sites: need.sites ? access.sites : [], dbs: need.dbs ? access.dbs : [] };
};
export const sameAccess = (a: Access, b: Access) => [a.sites, a.dbs].map((x) => [...x].sort().join()).join("|") === [b.sites, b.dbs].map((x) => [...x].sort().join()).join("|");
/** An account that could reach nothing at all is a mistake, not a choice. */
export const nothingPicked = (id: string, access: Access, role?: Role) => {
  const need = needs(role);
  return picksAccess(id) && (need.sites || need.dbs) && !(need.sites && access.sites.length) && !(need.dbs && access.dbs.length);
};

/** `isolate` of a site: on, trial (only noted, not refused), off, or no (it cannot be isolated). Not there on an older server. */
type Iso = "on" | "trial" | "off" | "no";
const MARK: Record<Iso, Key> = { on: "", trial: "roles.iso.off", off: "roles.iso.off", no: "roles.iso.no" };

/** What an account with this role may reach. The database is a separate choice: its name in .env can be changed by whoever may edit that file. */
export function AccessPicker({ value, onChange, role }: { value: Access; onChange: (a: Access) => void; role?: Role }) {
  const t = useT();
  const q = useLoad(async () => {
    const [s, d] = await Promise.all([
      get<{ sites: { name: string; system: boolean; copy?: object; isolate?: Iso }[] }>("/api/sites"),
      get<{ databases: Record<string, string[]>; system: string[] }>("/api/db").catch(() => null), // no database server: sites can still be chosen
    ]);
    const own = s.sites.filter((x) => !x.system && !x.copy);
    return {
      sites: own.map((x) => x.name),
      dbs: Object.entries(d?.databases ?? {}).flatMap(([engine, names]) => (names ?? []).filter((n) => !d?.system.includes(n)).map((n) => `${engine}/${n}`)),
      marks: Object.fromEntries(own.map((x) => [x.name, MARK[x.isolate ?? "on"]])),
    };
  });
  const need = needs(role);
  const marks = q.data?.marks ?? {};
  const flip = (key: keyof Access, name: string) => onChange({ ...value, [key]: value[key].includes(name) ? value[key].filter((x) => x !== name) : [...value[key], name] });
  const group = (key: keyof Access, label: string, none: string) => {
    const names = [...new Set([...(q.data?.[key] ?? []), ...value[key]])].sort();
    return (
      <fieldset className="fieldset">
        <legend>{label}</legend>
        {key === "sites" && names.some((n) => marks[n]) && <p className="small muted">{t("roles.iso.d")}</p>}
        <div className="access-list">
          {names.length === 0 && <span className="small muted">{none}</span>}
          {names.map((n) => (
            <label key={n} className="check">
              <input type="checkbox" checked={value[key].includes(n)} onChange={() => flip(key, n)} />
              <span className="row"><span className="mono wrap-any">{n}</span>{key === "sites" && marks[n] && <Tag>{t(marks[n])}</Tag>}</span>
            </label>
          ))}
        </div>
      </fieldset>
    );
  };
  const unneeded = (why: string) => <p className="small muted">{why}</p>;
  return (
    <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
      <div className="stack">
        {need.sites ? group("sites", t("settings.users.op.sites"), t("settings.users.op.emptySites")) : unneeded(t("roles.acc.siteless"))}
        {need.dbs ? group("dbs", t("settings.users.op.dbs"), t("settings.users.op.emptyDbs")) : unneeded(t("roles.acc.dbless"))}
      </div>
    </State>
  );
}
