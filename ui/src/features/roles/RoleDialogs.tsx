import { useState } from "react";
import { errText, post } from "../../api";
import { t, useT } from "../../i18n";
import { Alert, ConfirmDialog, Field, Modal } from "../../ui";
import { useBusy } from "../manage/busy";
import { MAX_NAME, nameTaken, ROLES, rolePath, roleTitle, type Role, type RoleUser } from "./model";

export type Note = { tone: "ok" | "bad"; text: string } | null;
type What = "copy" | "disable" | "remove";

interface ActionProps {
  roles: Role[];
  reload: () => Promise<void>;
  say: (n: Note) => void;
  /** Opens the settings of an account. */
  onAccount: (name: string) => void;
  /** The role was deleted. */
  onGone?: () => void;
}

/** What can be done with a role: the same in its row and on its page. */
export function useRoleActions({ roles, reload, say, onAccount, onGone }: ActionProps) {
  const t = useT();
  const [ask, setAsk] = useState<{ what: What; role: Role } | null>(null);
  const busy = useBusy();
  const enable = (r: Role) => void busy.run(r.id, async () => {
    try {
      await post(rolePath(r.id, "/enable"));
      await reload();
      say({ tone: "ok", text: t("roles.on.done", { name: roleTitle(r) }) });
    } catch (x) {
      say({ tone: "bad", text: errText(x) });
    }
  });
  const close = () => setAsk(null);
  const dialog = ({ what, role: r }: { what: What; role: Role }) => {
    const name = roleTitle(r);
    if (what === "copy") return <CreateRole roles={roles} from={r} onClose={close} onDone={(id, made) => { close(); openNew(id, made, say); }} />;
    if (what === "disable") return <DisableRole role={r} onClose={close} onDone={async () => { close(); await reload(); say({ tone: "ok", text: t("roles.off.done", { name }) }); }} />;
    if (r.users.length > 0) return <StillUsed role={r} onClose={close} onAccount={(who) => { close(); onAccount(who); }} />;
    return (
      <ConfirmDialog
        title={t("roles.rm.t", { name })}
        word={name}
        verb={t("roles.end.rm")}
        body={<p>{t("roles.end.rmD")}</p>}
        onClose={close}
        onConfirm={async () => {
          await post(rolePath(r.id, "/remove"), { confirm: name });
          say({ tone: "ok", text: t("roles.rm.done", { name }) });
          if (onGone) onGone();
          else await reload();
        }}
      />
    );
  };
  return { ask: (what: What, role: Role) => setAsk({ what, role }), enable, busy, dialog: ask && dialog(ask) };
}

/** A new role is not finished until its rights are set, so its page opens right away. */
export function openNew(id: string, name: string, say: (n: Note) => void) {
  say({ tone: "ok", text: t("roles.made", { name }) });
  location.hash = `#/pengguna/peran/${id}`;
}

/** `from`: the role whose Copy button was pressed. Without it, what to start from is chosen here. */
export function CreateRole({ roles, from, onClose, onDone }: { roles: Role[]; from?: Role; onClose: () => void; onDone: (id: string, name: string) => void }) {
  const t = useT();
  const [name, setName] = useState("");
  const [start, setStart] = useState(from?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const source = roles.find((r) => r.id === start);
  const taken = !busy && name.trim() !== "" && nameTaken(name, roles);
  const what = !source ? t("roles.from.blankD") : source.id === "viewer" ? t("roles.from.viewerD") : t("roles.from.copyD", { name: roleTitle(source) });
  return (
    <Modal title={from ? t("roles.copyT", { name: roleTitle(from) }) : t("roles.add")} onClose={onClose}>
      <form
        className="stack"
        autoComplete="off"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr("");
          try {
            const { id } = await post<{ id: string }>(ROLES, { name: name.trim(), from: start });
            onDone(id, name.trim());
          } catch (x) {
            setErr(errText(x));
            setBusy(false);
          }
        }}
      >
        <Field label={t("roles.name")} hint={taken ? t("roles.nameTaken", { name: name.trim() }) : t("roles.nameHint")}>
          {(id, dd) => <input id={id} aria-describedby={dd} aria-invalid={taken} data-autofocus placeholder={t("roles.namePh")} maxLength={MAX_NAME} value={name} onChange={(e) => setName(e.target.value)} required />}
        </Field>
        {from ? <p className="small muted">{what}</p> : (
          <Field label={t("roles.from")} hint={what}>
            {(id, dd) => (
              <select id={id} aria-describedby={dd} value={start} onChange={(e) => setStart(e.target.value)}>
                <option value="">{t("roles.from.blank")}</option>
                {roles.filter((r) => r.id !== "admin").map((r) => <option key={r.id} value={r.id}>{t("roles.from.copy", { name: roleTitle(r) })}</option>)}
              </select>
            )}
          </Field>
        )}
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" disabled={busy || name.trim() === "" || taken}>{busy ? t("common.processing") : t("roles.add")}</button>
        </div>
      </form>
    </Modal>
  );
}

const Who = ({ u }: { u: RoleUser }) => <span className="wrap-any">{u.display_name || u.name}{u.display_name && <span className="small muted mono"> @{u.name}</span>}</span>;

/** Who is shut out by it. It can be undone, so no name has to be typed. No data-autofocus here and below: with many accounts it would scroll past the message. */
function DisableRole({ role, onClose, onDone }: { role: Role; onClose: () => void; onDone: () => Promise<void> }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const n = role.users.length;
  const go = async () => {
    setBusy(true);
    setErr("");
    try {
      await post(rolePath(role.id, "/disable"));
      await onDone();
    } catch (x) {
      setErr(errText(x));
      setBusy(false);
    }
  };
  return (
    <Modal title={t("roles.off.t", { name: roleTitle(role) })} onClose={onClose}>
      <div className="stack">
        {n === 0 ? <p>{t("roles.off.nobody")}</p> : (
          <>
            <p>{t("roles.off.who", { n })}</p>
            <ul className="bullets">{role.users.map((u) => <li key={u.name}><Who u={u} /></li>)}</ul>
            <p className="small muted">{t("roles.off.kept")}</p>
          </>
        )}
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-danger" disabled={busy} onClick={() => void go()}>{busy ? t("common.processing") : t("roles.disable")}</button>
        </div>
      </div>
    </Modal>
  );
}

/** A role in use is not deleted: its accounts would be left without one. Each of them is one press away from its new role. */
function StillUsed({ role, onClose, onAccount }: { role: Role; onClose: () => void; onAccount: (name: string) => void }) {
  const t = useT();
  return (
    <Modal title={t("roles.used.t", { name: roleTitle(role) })} onClose={onClose}>
      <div className="stack">
        <p>{t("roles.used.d", { n: role.users.length })}</p>
        <ul className="list">
          {role.users.map((u) => (
            <li key={u.name} className="list-row">
              <Who u={u} />
              <button type="button" className="btn btn-sm" onClick={() => onAccount(u.name)}>{t("roles.used.go")}<span className="sr"> {u.name}</span></button>
            </li>
          ))}
        </ul>
      </div>
    </Modal>
  );
}
