import { useServices } from "../../data";
import { useT } from "../../i18n";
import { APP_NAME, NAME } from "../../pages/Installer";
import { Alert, Field } from "../../ui";
import { ENGINES, engineOff, engineOption } from "../db/engines";
import { usePhpVersions } from "./usePhpVersions";

/** Database names the server accepts (core.DbRE). A site name may start with a digit, a database name may not. */
const DB_NAME = /^[a-z][a-z0-9_]{0,31}$/;
/** Same as core.SiteRE. A site whose folder is created by the panel has the shorter limit in NAME. */
const LONG_NAME = "[a-z0-9]([a-z0-9\\-]{0,38}[a-z0-9])?";

/** What the four sources in Add site share: the name, whether the site already exists, and how it is created. */
export interface Draft {
  name: string;
  setName: (v: string) => void;
  /** The site is there but its database is not: a retry must only create the database, not the same site again. */
  created: boolean;
  busy: boolean;
  err: string;
  create: (path: "/api/sites" | "/api/sites/new", body: Record<string, unknown>, db: string) => Promise<void>;
  close: () => void;
  skipDb: () => void;
}
/** `from` tells the site page where the site came from, so it can open on the next step. */
export type Done = (name: string, db?: string, from?: "git" | "app") => void;

export const dbNameOf = (site: string) => site.replace(/-/g, "_");
export const dbNameOk = (site: string) => DB_NAME.test(dbNameOf(site));

/** `app`: the site also runs as a worker, whose name starts with a letter. */
export function NameField({ d, long, app, focus, disabled }: { d: Draft; long?: boolean; app?: boolean; focus?: boolean; disabled?: boolean }) {
  const t = useT();
  return (
    <Field label={t("dev.col.name")} hint={t("dev.site.nameHint", { name: d.name || t("dev.site.nameWord") })}>
      {(id, dd) => <input id={id} aria-describedby={dd} data-autofocus={focus || undefined} placeholder={t("dev.site.namePh")} pattern={app ? APP_NAME : long ? LONG_NAME : NAME} title={t(app ? "ops.in.appNameTitle" : long ? "src.nameTitle" : "ops.in.siteNameTitle")} maxLength={long ? 40 : 30} value={d.name} disabled={d.created || disabled} onChange={(e) => d.setName(e.target.value.toLowerCase())} required autoComplete="off" spellCheck={false} />}
    </Field>
  );
}

export function PhpField({ value, set, disabled }: { value: string; set: (v: string) => void; disabled?: boolean }) {
  const t = useT();
  const versions = usePhpVersions();
  return (
    <Field label={t("dev.site.phpVer")}>
      {(id) => (
        <select id={id} value={value} disabled={disabled} onChange={(e) => set(e.target.value)}>
          {versions.map((v) => <option key={v}>{v}</option>)}
        </select>
      )}
    </Field>
  );
}

export function ApacheCheck({ on, set, disabled }: { on: boolean; set: (v: boolean) => void; disabled?: boolean }) {
  const t = useT();
  return (
    <label className="check">
      <input type="checkbox" checked={on} disabled={disabled} onChange={(e) => set(e.target.checked)} />
      {t("dev.site.apache")}
    </label>
  );
}

/** `made`: the text about a database that will be created, when it differs from the usual one; it gets {name}. */
export function DbField({ d, value, set, disabled, made = "dev.site.dbHintOn" }: { d: Draft; value: string; set: (v: string) => void; disabled?: boolean; made?: string }) {
  const t = useT();
  const svcs = useServices().data?.services;
  const name = dbNameOf(d.name);
  return (
    <>
      <Field label={t("dev.site.dbOpt")} hint={value ? t(made, { name: name || t("dev.site.nameWord") }) : t("dev.site.dbHintOff")}>
        {(id, dd) => (
          <select id={id} aria-describedby={dd} value={value} disabled={disabled} onChange={(e) => set(e.target.value)}>
            <option value="">{t("dev.site.noDb")}</option>
            {ENGINES.map((en) => <option key={en} value={en} disabled={!!engineOff(svcs, en)}>{engineOption(svcs, en)}</option>)}
          </select>
        )}
      </Field>
      {value && name && !dbNameOk(d.name) && <Alert tone="warn">{t("manage.site.dbName")}</Alert>}
    </>
  );
}

/** The error, then Cancel and Create. `db` is the chosen engine: once the site exists, the main button only makes the database. */
export function Actions({ d, db = "", ready }: { d: Draft; db?: string; ready: boolean }) {
  const t = useT();
  const dbBad = db !== "" && d.name !== "" && !dbNameOk(d.name);
  return (
    <>
      {d.err && <Alert>{d.err}</Alert>}
      <div className="row-end">
        {d.created ? <button type="button" className="btn" disabled={d.busy} onClick={d.skipDb}>{t("manage.site.dbSkip")}</button> : <button type="button" className="btn" onClick={d.close}>{t("common.cancel")}</button>}
        <button className="btn btn-primary" disabled={d.busy || dbBad || !d.name || !ready || (d.created && !db)}>
          {d.busy ? t("dev.task.creating") : d.created ? t("manage.site.dbRetry") : t("dev.site.create")}
        </button>
      </div>
    </>
  );
}
