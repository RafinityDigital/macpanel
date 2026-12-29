import { get } from "../../api";
import { useT } from "../../i18n";
import { Alert, State, useLoad } from "../../ui";

export interface Access { sites: string[]; dbs: string[] }

/** The body for the server: only an operator has sites and databases of their own. */
export const roleBody = (role: string, access: Access) => (role === "operator" ? { role, ...access } : { role });
export const sameAccess = (a: Access, b: Access) => [a.sites, a.dbs].map((x) => [...x].sort().join()).join("|") === [b.sites, b.dbs].map((x) => [...x].sort().join()).join("|");

/** What an operator may manage. The database is a separate choice: its name in .env can be changed by the operator. */
export function AccessPicker({ value, onChange }: { value: Access; onChange: (a: Access) => void }) {
  const t = useT();
  const q = useLoad(async () => {
    const [s, d] = await Promise.all([
      get<{ sites: { name: string; system: boolean; copy?: object }[] }>("/api/sites"),
      get<{ databases: Record<string, string[]>; system: string[] }>("/api/db").catch(() => null), // no database server: sites can still be chosen
    ]);
    return {
      sites: s.sites.filter((x) => !x.system && !x.copy).map((x) => x.name),
      dbs: Object.entries(d?.databases ?? {}).flatMap(([engine, names]) => (names ?? []).filter((n) => !d?.system.includes(n)).map((n) => `${engine}/${n}`)),
    };
  });
  const flip = (key: keyof Access, name: string) => onChange({ ...value, [key]: value[key].includes(name) ? value[key].filter((x) => x !== name) : [...value[key], name] });
  const group = (key: keyof Access, label: string, none: string) => {
    const names = [...new Set([...(q.data?.[key] ?? []), ...value[key]])].sort();
    return (
      <fieldset className="access-list">
        <legend>{label}</legend>
        {names.length === 0 && <span className="small muted">{none}</span>}
        {names.map((n) => (
          <label key={n} className="check"><input type="checkbox" checked={value[key].includes(n)} onChange={() => flip(key, n)} /><span className="mono wrap-any">{n}</span></label>
        ))}
      </fieldset>
    );
  };
  return (
    <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
      <div className="stack">
        {group("sites", t("settings.users.op.sites"), t("settings.users.op.emptySites"))}
        {group("dbs", t("settings.users.op.dbs"), t("settings.users.op.emptyDbs"))}
        <Alert tone="warn">{t("settings.users.op.warn")}</Alert>
      </div>
    </State>
  );
}
