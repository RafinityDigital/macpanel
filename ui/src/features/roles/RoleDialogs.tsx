import { useState } from "react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, ConfirmDialog, Modal } from "../../ui";
import { useBusy } from "../manage/busy";
import { rolePath, roleTitle, type Role, type RoleUser } from "./model";

export type Note = { tone: "ok" | "bad"; text: string } | null;
type What = "disable" | "remove";

interface ActionProps {
  reload: () => Promise<void>;
  say: (n: Note) => void;
  /** Opens the settings of an account. */
  onAccount: (name: string) => void;
  /** The role was deleted. */
  onGone: () => void;
}

/** Turning a role off and on, and deleting it. */
export function useRoleActions({ reload, say, onAccount, onGone }: ActionProps) {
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
          onGone();
        }}
      />
    );
  };
  return { ask: (what: What, role: Role) => setAsk({ what, role }), enable, busy, dialog: ask && dialog(ask) };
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
