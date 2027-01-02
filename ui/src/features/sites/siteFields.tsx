import { useServices } from "../../data";
import { useT } from "../../i18n";
import { SAID, nameErr } from "../../pages/Installer";
import { Alert, Field, FormEnd, Send, unless, type useReply } from "../../ui";
import { ENGINES, engineOff, engineOption } from "../db/engines";
import { usePhpVersions } from "./usePhpVersions";

/** Database names the server accepts (core.DbRE). A site name may start with a digit, a database name may not. */
const DB_NAME = /^[a-z][a-z0-9_]{0,31}$/;
type Reply = ReturnType<typeof useReply<keyof typeof SAID>>;

/** What the four sources in Add site share: the name, whether the site already exists, and how it is created. */
export interface Draft {
  name: string;
  setName: (v: string) => void;
  /** The site is there but its database is not: a retry must only create the database, not the same site again. */
  created: boolean;
  busy: boolean;
  said: Reply;
  create: (path: "/api/sites" | "/api/sites/new", body: Record<string, unknown>, db: string) => Promise<void>;
  close: () => void;
  skipDb: () => void;
}
/** `from` tells the site page where the site came from, so it can open on the next step. */
export type Done = (name: string, db?: string, from?: "git" | "app") => void;

export const dbNameOf = (site: string) => site.replace(/-/g, "_");
export const dbNameOk = (site: string) => DB_NAME.test(dbNameOf(site));

/** `app`: the site also runs as a worker, whose name starts with a letter. `reply`: what the server said about the name, when the form does not send through `d`. */
export function NameField({ d, long, app, focus, disabled, reply = d.said.at("name") }: { d: Draft; long?: boolean; app?: boolean; focus?: boolean; disabled?: boolean; reply?: string }) {
  const t = useT();
  return (
    <Field label={t("dev.col.name")} hint={t("dev.site.nameHint", { name: d.name || t("dev.site.nameWord") })} room={`${t("form.required")} ${t("dev.site.nameHint", { name: t("dev.site.nameWord") })}`} need={!d.name} err={nameErr(d.name, app ? "app" : long ? "long" : "site")} late={d.name.endsWith("-")} reply={reply}>
      {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} data-autofocus={focus || undefined} placeholder={t("dev.site.namePh")} maxLength={long ? 40 : 30} value={d.name} disabled={d.created || disabled} onChange={(e) => d.setName(e.target.value.toLowerCase())} required autoComplete="off" spellCheck={false} />}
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
    <Field label={t("dev.site.dbOpt")} hint={value ? t(made, { name: name || t("dev.site.nameWord") }) : t("dev.site.dbHintOff")} err={unless(value && name, dbNameOk(d.name), t("manage.site.dbName"))} room={value ? t("manage.site.dbName") : undefined}>
      {(id, dd, bad) => (
        <select id={id} aria-describedby={dd} aria-invalid={bad} value={value} disabled={disabled} onChange={(e) => set(e.target.value)}>
          <option value="">{t("dev.site.noDb")}</option>
          {ENGINES.map((en) => <option key={en} value={en} disabled={!!engineOff(svcs, en)}>{engineOption(svcs, en)}</option>)}
        </select>
      )}
    </Field>
  );
}

/** The error, then Cancel and Create. `db` is the chosen engine: once the site exists, the main button only makes the database. `lacks`: see FormEnd. */
export function Actions({ d, db = "", lacks = [] }: { d: Draft; db?: string; lacks?: (string | false)[] }) {
  const t = useT();
  return (
    <>
      {d.said.rest && <Alert>{d.said.rest}</Alert>}
      <FormEnd lacks={[...lacks, d.created && !db && t("dev.site.lack.db")]}>
        {d.created ? <button type="button" className="btn" disabled={d.busy} onClick={d.skipDb}>{t("manage.site.dbSkip")}</button> : <button type="button" className="btn" onClick={d.close}>{t("common.cancel")}</button>}
        <Send busy={d.busy}>{d.busy ? t("dev.task.creating") : d.created ? t("manage.site.dbRetry") : t("dev.site.create")}</Send>
      </FormEnd>
    </>
  );
}
