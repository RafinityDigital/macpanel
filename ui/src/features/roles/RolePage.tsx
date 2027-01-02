import { useLayoutEffect, useState, type MouseEvent } from "react";
import { ArrowLeft, Copy, UserCog } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, EmptyState, Field, Modal, PageHead, State, Tag, useLoad } from "../../ui";
import { Part } from "../accounts/Part";
import { PageNote } from "../manage/PageNote";
import { useRefocus } from "../ui/useRefocus";
import { focusIn } from "../ui/useStep";
import { someNames } from "../waf/guard";
import { copyable, GROUPS, given, LIST, MAX_NAME, nameTaken, NEEDS, newRole, ROLES, rolePath, roleTitle, sameRights, userName, type Right, type Role } from "./model";
import { useRoleActions, type Note } from "./RoleDialogs";

/** What no role can include. The reason is the same for all of them, so it is said once. */
const ADMIN_ONLY = ["roles.only.accounts", "nav.updates", "roles.only.network", "nav.system", "roles.only.public", "attack.title"];

/** Links away from the form ask first when something in it is not saved. */
function useLeave(dirty: boolean, text: string) {
  const t = useT();
  const [to, setTo] = useState("");
  const link = (href: string) => ({
    href,
    onClick: (e: MouseEvent) => {
      if (!dirty) return;
      e.preventDefault();
      setTo(href);
    },
  });
  const dialog = to && (
    <Modal title={t("dev.sd.unsaved")} onClose={() => setTo("")}>
      <div className="stack">
        <p>{text}</p>
        <div className="row-end">
          <button type="button" className="btn" data-autofocus onClick={() => setTo("")}>{t("dev.sd.stay")}</button>
          <button type="button" className="btn btn-danger" onClick={() => { setTo(""); location.hash = to; }}>{t("dev.sd.discard")}</button>
        </div>
      </div>
    </Modal>
  );
  return { link, dialog };
}

/** One role: who uses it, its rights per part of the panel, and what can be done with it. */
export function RolePage({ id, note, say, onAccount }: { id: string; note: Note; say: (n: Note) => void; onAccount: (name: string) => void }) {
  const t = useT();
  const q = useLoad(() => get<{ roles: Role[] }>(ROLES), [id]);
  useRefocus();
  const roles = q.data?.roles ?? [];
  const role = roles.find((r) => r.id === id);
  const [dirty, setDirty] = useState(false);
  const leave = useLeave(dirty, t("roles.leave"));
  const act = useRoleActions({ reload: q.reload, say, onAccount, onGone: () => { location.hash = LIST; } });
  const n = role?.users.length ?? 0;
  const save = async (r: Role, name: string, desc: string, rights: Right[]) => {
    await post(rolePath(r.id), { name, desc, rights });
    await q.reload();
    say({ tone: "ok", text: n ? t("roles.saved", { name, n }) : t("roles.savedOnly", { name }) });
  };
  return (
    <>
      <PageHead
        title={role ? roleTitle(role) : t("settings.users.role")}
        desc={role && (n ? t("roles.usedBy", { n, names: someNames(role.users.map(userName)) }) : t("roles.usedByNobody"))}
        action={
          <>
            <a className="btn" {...leave.link(LIST)}><ArrowLeft size={18} aria-hidden="true" />{t("roles.all")}</a>
            {role && role.id !== "admin" && <a className="btn" {...leave.link(newRole(role.id))}><Copy size={18} aria-hidden="true" />{t("roles.copy")}</a>}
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
            <RoleForm key={role.id} role={role} roles={roles} onDirty={setDirty} say={say} onSave={(...form) => save(role, ...form)} />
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
      {leave.dialog}
    </>
  );
}

/** The same form for a role that is not there yet: it exists only after Create role is pressed. `from`: the role whose Copy was pressed. */
export function NewRolePage({ from, note, say }: { from: string; note: Note; say: (n: Note) => void }) {
  const t = useT();
  const q = useLoad(() => get<{ roles: Role[] }>(ROLES));
  const [dirty, setDirty] = useState(false);
  const leave = useLeave(dirty, t("roles.leaveNew"));
  const roles = q.data?.roles ?? [];
  const create = async (name: string, desc: string, rights: Right[]) => {
    await post(ROLES, { name, desc, rights });
    say({ tone: "ok", text: t("roles.made", { name }) });
    location.hash = LIST;
  };
  return (
    <>
      <PageHead title={t("roles.add")} desc={t("roles.newD")} action={<a className="btn" {...leave.link(LIST)}><ArrowLeft size={18} aria-hidden="true" />{t("roles.all")}</a>} />
      <PageNote note={note} onClose={() => say(null)} />
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <RoleForm from={from} roles={roles} onDirty={setDirty} say={say} onSave={create} cancel={<a className="btn" {...leave.link(LIST)}>{t("common.cancel")}</a>} />
      </State>
      {leave.dialog}
    </>
  );
}

interface FormProps {
  /** The role that is changed; without it the form makes a new one. */
  role?: Role;
  from?: string;
  roles: Role[];
  onDirty: (d: boolean) => void;
  say: (n: Note) => void;
  onSave: (name: string, desc: string, rights: Right[]) => Promise<void>;
  cancel?: React.ReactNode;
}

function RoleForm({ role, from = "", roles, onDirty, say, onSave, cancel }: FormProps) {
  const t = useT();
  const sources = copyable(roles);
  const rightsOf = (id: string) => given(sources.find((r) => r.id === id)?.rights ?? []);
  const was = { name: role?.name ?? "", desc: role?.desc ?? "" };
  const [name, setName] = useState(was.name);
  const [desc, setDesc] = useState(was.desc);
  const [start, setStart] = useState(sources.some((r) => r.id === from) ? from : "");
  const base = role ? role.rights : rightsOf(start);
  // What was pressed, also while its condition is off: turned on again, the rights that went off with it come back as they were.
  const [picked, setPicked] = useState<Right[]>(base);
  /** Another role to start from was chosen after the switches were changed. */
  const [swap, setSwap] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const rights = given(picked);
  const touched = !sameRights(rights, base);
  const dirty = name.trim() !== was.name || desc.trim() !== was.desc || touched;
  // A layout effect, as in the settings of a site: once the page says "saved", leaving asks nothing.
  useLayoutEffect(() => {
    onDirty(dirty);
    return () => onDirty(false);
  }, [dirty, onDirty]);
  const taken = !busy && nameTaken(name, roles, role?.id);
  const lacks = [
    ...(name.trim() === "" ? [t("roles.lack.name")] : taken ? [t("roles.lack.taken")] : []),
    ...(rights.length === 0 ? [t("roles.lack.right")] : []),
  ];
  const n = role?.users.length ?? 0;
  const source = sources.find((r) => r.id === start);
  const flip = (r: Right) => setPicked((p) => (p.includes(r) ? p.filter((x) => x !== r) : [...p, r]));
  const undo = () => { setName(was.name); setDesc(was.desc); setPicked(base); };
  const startFrom = (id: string) => { setStart(id); setPicked(rightsOf(id)); setSwap(null); };
  const save = async () => {
    setBusy(true);
    say(null);
    try {
      await onSave(name.trim(), desc.trim(), rights);
      setPicked(rights);
    } catch (x) {
      say({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  const state = lacks.length > 0 ? t("roles.lacks", { what: lacks.join(", ") }) : !role ? t("roles.nRights", { n: rights.length }) : n ? t("roles.applies", { n }) : t("roles.usedByNobody");
  return (
    <>
      <form className="stack-l" autoComplete="off" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <Card title={t(role ? "roles.basics" : "roles.basicsNew")}>
          <div className="grid2">
            <Field label={t("roles.name")} bad={taken} hint={taken ? t("roles.nameTaken", { name: name.trim() }) : `${name.trim() ? "" : `${t("roles.required")} `}${t("roles.nameHint")}`}>
              {(id, dd) => <input id={id} ref={role ? undefined : focusIn} aria-describedby={dd} aria-invalid={taken} placeholder={t("roles.namePh")} maxLength={MAX_NAME} value={name} onChange={(e) => setName(e.target.value)} required />}
            </Field>
            <Field label={t("roles.desc")} hint={t("roles.descHint")}>
              {(id, dd) => <input id={id} aria-describedby={dd} placeholder={t("roles.descPh")} maxLength={120} value={desc} onChange={(e) => setDesc(e.target.value)} />}
            </Field>
            {!role && (
              <Field label={t("roles.from")} hint={!source ? t("roles.from.blankD") : source.id === "viewer" ? t("roles.from.viewerD") : t("roles.from.copyD", { name: roleTitle(source) })}>
                {(id, dd) => (
                  <select id={id} aria-describedby={dd} value={start} onChange={(e) => (touched ? setSwap(e.target.value) : startFrom(e.target.value))}>
                    <option value="">{t("roles.from.blank")}</option>
                    {sources.map((r) => <option key={r.id} value={r.id}>{t("roles.from.copy", { name: roleTitle(r) })}</option>)}
                  </select>
                )}
              </Field>
            )}
          </div>
        </Card>
        <Rights rights={rights} lost={picked.filter((r) => !rights.includes(r))} onFlip={flip} busy={busy} />
        <AdminOnly />
        <div className={`sticky-bar ${!role || dirty ? "on" : ""}`}>
          <span id="role-state" className="row small" aria-live="polite">
            {role && !dirty ? t("roles.clean") : <>{role && <Chip tone="warn">{t("roles.dirty")}</Chip>}{state}</>}
          </span>
          <span className="row-end">
            {role ? dirty && <button type="button" className="btn" disabled={busy} onClick={undo}>{t("roles.undo")}</button> : cancel}
            <button className="btn btn-primary" aria-describedby="role-state" disabled={busy || lacks.length > 0 || (!!role && !dirty)}>{role ? t(busy ? "dev.php.saving" : "common.save") : t(busy ? "settings.creating" : "roles.add")}</button>
          </span>
        </div>
      </form>
      {swap !== null && (
        <Modal title={t("roles.swap.t")} onClose={() => setSwap(null)}>
          <div className="stack">
            <p>{swap ? t("roles.swap.d", { name: roleTitle(sources.find((r) => r.id === swap)!) }) : t("roles.swap.blank")}</p>
            <div className="row-end">
              <button type="button" className="btn" data-autofocus onClick={() => setSwap(null)}>{t("common.cancel")}</button>
              <button type="button" className="btn btn-danger" onClick={() => startFrom(swap)}>{t("roles.swap.go")}</button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}

/** The right that has to be turned on first: for a webhook that is Deploy, but without `view` Deploy itself cannot be turned on. */
const blocker = (r: Right, rights: readonly Right[]): Right | undefined => {
  const need = NEEDS[r];
  return need && !rights.includes(need) ? blocker(need, rights) ?? need : undefined;
};

/** One card per part of the panel, one row per right. Without `onFlip` the rows only say what Read-only may do, and it sees every site. `lost`: what was chosen but went off together with its condition. */
function Rights({ rights, lost = [], onFlip, busy = false }: { rights: Right[]; lost?: Right[]; onFlip?: (r: Right) => void; busy?: boolean }) {
  const t = useT();
  /** Said in the row of the condition, once something went off together with it. Before that the description of both rows is enough. */
  const says = (r: Right) => !!onFlip && !rights.includes(r) && !blocker(r, rights) && lost.some((x) => blocker(x, rights) === r);
  return GROUPS.map((g) => (
    <Card key={g.id} title={t(g.title)} icon={g.icon}>
      {g.rights.map(({ id, risky }) => {
        const on = rights.includes(id);
        const by = blocker(id, rights);
        return (
          <div key={id} className="stack part">
            <div className="set-row">
              <div>
                <h3 className="h3 row"><span id={`right-${id}`}>{t(`roles.r.${id}`)}</span>{risky && onFlip && <Chip tone="warn">{t("roles.risky")}</Chip>}</h3>
                <p id={`right-${id}-d`} className="small muted">{t(id === "view" && !onFlip ? "roles.r.view.all" : `roles.r.${id}.d`)}</p>
              </div>
              {onFlip ? (
                <button type="button" role="switch" aria-checked={on} aria-labelledby={`right-${id}`} aria-describedby={`right-${by ?? id}-${by && says(by) ? "why" : "d"}`} disabled={busy || !!by} className={`switch ${on ? "on" : ""}`} onClick={() => onFlip(id)}>
                  <span className="switch-knob" />
                </button>
              ) : <Chip tone={on ? "ok" : "mute"}>{t(on ? "roles.yes" : "roles.no")}</Chip>}
            </div>
            {says(id) && <div id={`right-${id}-why`}><Alert tone="warn">{t(`roles.need.${id}`)}</Alert></div>}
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
