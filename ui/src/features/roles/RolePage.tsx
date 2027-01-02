import { useLayoutEffect, useState, type MouseEvent } from "react";
import { ArrowLeft, Copy, UserCog } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, EmptyState, Field, Modal, PageHead, State, Tag, useLoad } from "../../ui";
import { Part } from "../accounts/Part";
import { PageNote } from "../manage/PageNote";
import { useRefocus } from "../ui/useRefocus";
import { someNames } from "../waf/guard";
import { GROUPS, given, MAX_NAME, nameTaken, ROLES, rolePath, roleTitle, sameRights, userName, type Right, type Role } from "./model";
import { useRoleActions, type Note } from "./RoleDialogs";

const LIST = "#/pengguna/peran";
/** What no role can include. The reason is the same for all of them, so it is said once. */
const ADMIN_ONLY = ["roles.only.accounts", "nav.updates", "roles.only.network", "nav.system", "roles.only.public", "attack.title"];

/** One role: who uses it, its rights per part of the panel, and what can be done with it. */
export function RolePage({ id, note, say, onAccount }: { id: string; note: Note; say: (n: Note) => void; onAccount: (name: string) => void }) {
  const t = useT();
  const q = useLoad(() => get<{ roles: Role[] }>(ROLES), [id]);
  useRefocus();
  const roles = q.data?.roles ?? [];
  const role = roles.find((r) => r.id === id);
  const [dirty, setDirty] = useState(false);
  /** What was pressed while something is not saved yet. */
  const [leaving, setLeaving] = useState<(() => void) | null>(null);
  const act = useRoleActions({ roles, reload: q.reload, say, onAccount, onGone: () => { location.hash = LIST; } });
  const back = (e: MouseEvent) => {
    if (!dirty) return;
    e.preventDefault();
    setLeaving(() => () => { location.hash = LIST; });
  };
  const copy = () => role && (dirty ? setLeaving(() => () => act.ask("copy", role)) : act.ask("copy", role));
  const n = role?.users.length ?? 0;
  return (
    <>
      <PageHead
        title={role ? roleTitle(role) : t("settings.users.role")}
        desc={role && (n ? t("roles.usedBy", { n, names: someNames(role.users.map(userName)) }) : t("roles.usedByNobody"))}
        action={
          <>
            <a className="btn" href={LIST} onClick={back}><ArrowLeft size={18} aria-hidden="true" />{t("roles.all")}</a>
            {role && role.id !== "admin" && <button type="button" className="btn" onClick={copy}><Copy size={18} aria-hidden="true" />{t("roles.copy")}</button>}
          </>
        }
      />
      <PageNote note={note} onClose={() => say(null)} />
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        {!role ? (
          <Card><EmptyState kind="off" icon={UserCog} title={t("roles.gone")} desc={t("roles.goneD")} action={{ label: t("roles.all"), href: LIST }} /></Card>
        ) : role.fixed ? <Fixed role={role} /> : (
          <>
            {!role.on && <Alert tone="warn">{t("roles.isOff")}</Alert>}
            <RoleForm key={role.id} role={role} roles={roles} onDirty={setDirty} reload={q.reload} say={say} />
            <AdminOnly />
            <Card title={t(role.on ? "roles.end.t" : "roles.end.tOff")}>
              <Part title={t(role.on ? "roles.end.off" : "roles.end.on")} desc={t(role.on ? "roles.end.offD" : "roles.end.onD")}>
                <button type="button" className="btn" aria-disabled={act.busy.has(role.id)} onClick={() => (role.on ? act.ask("disable", role) : act.enable(role))}>{t(role.on ? "roles.disable" : "roles.enable")}</button>
              </Part>
              <Part title={t("roles.end.rm")} desc={n ? t("roles.end.rmUsed", { n }) : t("roles.end.rmD")}>
                <button type="button" className="btn btn-danger-ghost" onClick={() => act.ask("remove", role)}>{t("roles.remove")}</button>
              </Part>
            </Card>
          </>
        )}
      </State>
      {act.dialog}
      {leaving && (
        <Modal title={t("dev.sd.unsaved")} onClose={() => setLeaving(null)}>
          <div className="stack">
            <p>{t("roles.leave")}</p>
            <div className="row-end">
              <button type="button" className="btn" data-autofocus onClick={() => setLeaving(null)}>{t("dev.sd.stay")}</button>
              <button type="button" className="btn btn-danger" onClick={() => { setLeaving(null); leaving(); }}>{t("dev.sd.discard")}</button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}

function RoleForm({ role, roles, onDirty, reload, say }: { role: Role; roles: Role[]; onDirty: (d: boolean) => void; reload: () => Promise<void>; say: (n: Note) => void }) {
  const t = useT();
  const [name, setName] = useState(role.name);
  const [desc, setDesc] = useState(role.desc);
  // What was pressed, also while `view` is off: turned on again, the other Website rights come back as they were.
  const [picked, setPicked] = useState<Right[]>(role.rights);
  const [busy, setBusy] = useState(false);
  const rights = given(picked);
  const dirty = name.trim() !== role.name || desc.trim() !== role.desc || !sameRights(rights, role.rights);
  // A layout effect, as in the settings of a site: once the page says "saved", leaving asks nothing.
  useLayoutEffect(() => {
    onDirty(dirty);
    return () => onDirty(false);
  }, [dirty, onDirty]);
  const taken = nameTaken(name, roles, role.id);
  const n = role.users.length;
  const flip = (r: Right) => setPicked((p) => (p.includes(r) ? p.filter((x) => x !== r) : [...p, r]));
  const undo = () => { setName(role.name); setDesc(role.desc); setPicked(role.rights); };
  const save = async () => {
    setBusy(true);
    say(null);
    try {
      await post(rolePath(role.id), { name: name.trim(), desc: desc.trim(), rights });
      await reload();
      setPicked(rights);
      say({ tone: "ok", text: n ? t("roles.saved", { name: name.trim(), n }) : t("roles.savedOnly", { name: name.trim() }) });
    } catch (x) {
      say({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="stack-l" autoComplete="off" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <Card title={t("roles.basics")}>
        <div className="grid2">
          <Field label={t("roles.name")} hint={taken ? t("roles.nameTaken", { name: name.trim() }) : t("roles.nameHint")}>
            {(id, dd) => <input id={id} aria-describedby={dd} aria-invalid={taken} placeholder={t("roles.namePh")} maxLength={MAX_NAME} value={name} onChange={(e) => setName(e.target.value)} required />}
          </Field>
          <Field label={t("roles.desc")} hint={t("roles.descHint")}>
            {(id, dd) => <input id={id} aria-describedby={dd} placeholder={t("roles.descPh")} maxLength={120} value={desc} onChange={(e) => setDesc(e.target.value)} />}
          </Field>
        </div>
      </Card>
      <Rights rights={rights} onFlip={flip} busy={busy} />
      <div className={`sticky-bar ${dirty ? "on" : ""}`}>
        <span className="row small" aria-live="polite">
          {dirty ? <><Chip tone="warn">{t("roles.dirty")}</Chip>{n ? t("roles.applies", { n }) : t("roles.usedByNobody")}</> : t("roles.clean")}
        </span>
        <span className="row-end">
          {dirty && <button type="button" className="btn" disabled={busy} onClick={undo}>{t("roles.undo")}</button>}
          <button className="btn btn-primary" disabled={busy || !dirty || taken || name.trim() === ""}>{busy ? t("dev.php.saving") : t("common.save")}</button>
        </span>
      </div>
    </form>
  );
}

/** One card per part of the panel, one row per right. Without `onFlip` the rows only say what Read-only may do, and it sees every site. */
function Rights({ rights, onFlip, busy = false }: { rights: Right[]; onFlip?: (r: Right) => void; busy?: boolean }) {
  const t = useT();
  return GROUPS.map((g) => (
    <Card key={g.id} title={t(g.title)} icon={g.icon}>
      {g.rights.map(({ id, risky }) => {
        const on = rights.includes(id);
        const shut = g.id === "site" && id !== "view" && !rights.includes("view");
        return (
          <div key={id} className="stack part">
            <div className="set-row">
              <div>
                <h3 className="h3 row"><span id={`right-${id}`}>{t(`roles.r.${id}`)}</span>{risky && onFlip && <Chip tone="warn">{t("roles.risky")}</Chip>}</h3>
                <p id={`right-${id}-d`} className="small muted">{t(id === "view" && !onFlip ? "roles.r.view.all" : `roles.r.${id}.d`)}</p>
              </div>
              {onFlip ? (
                <button type="button" role="switch" aria-checked={on} aria-labelledby={`right-${id}`} aria-describedby={shut ? "right-shut" : `right-${id}-d`} disabled={busy || shut} className={`switch ${on ? "on" : ""}`} onClick={() => onFlip(id)}>
                  <span className="switch-knob" />
                </button>
              ) : <Chip tone={on ? "ok" : "mute"}>{t(on ? "roles.yes" : "roles.no")}</Chip>}
            </div>
            {onFlip && id === "view" && !on && <div id="right-shut"><Alert tone="warn">{t("roles.needView")}</Alert></div>}
          </div>
        );
      })}
    </Card>
  ));
}

/** Admin and Read-only: what they may do, and why nothing can be changed here. */
function Fixed({ role }: { role: Role }) {
  const t = useT();
  return (
    <>
      <Card title={t("roles.fixed.t")}><p className="small">{t(`roles.fixed.${role.id}`)}</p></Card>
      {role.id !== "admin" && <Rights rights={role.rights} />}
      <AdminOnly />
    </>
  );
}

function AdminOnly() {
  const t = useT();
  return (
    <Card title={t("roles.only.t")}>
      <p className="small muted">{t("roles.only.d")}</p>
      <ul className="env-names">{ADMIN_ONLY.map((k) => <li key={k}><Tag>{t(k)}</Tag></li>)}</ul>
    </Card>
  );
}
