import { useState, type ReactNode } from "react";
import { Lock, Plus, UserPlus } from "lucide-react";
import { errText, fmtTime, get, getRole, post } from "../api";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, Field, Modal, PageHead, State, useLoad } from "../ui";
import { SecretDialog } from "./DbUsers";
import { Avatar } from "../features/profile/avatar";
import { ActionNote } from "../features/ui/ActionNote";
import { OK_MS, useExpire } from "../features/ui/useExpire";
import { useRefocus } from "../features/ui/useRefocus";
import { focusIn, useStep } from "../features/ui/useStep";
import { AccessPicker, roleBody, sameAccess, type Access } from "../features/accounts/AccessPicker";
import { useT } from "../i18n";

interface Acc {
  name: string;
  role: string;
  disabled: boolean;
  totp_on: boolean;
  must_change: boolean;
  created: number;
  self: boolean;
  display_name: string;
  avatar: string;
  last_login?: number;
  sessions?: number;
  access?: Access;
}
type Secret = { title: string; label: string; value: string; note?: string } | null;

export default function Users() {
  const t = useT();
  if (getRole() !== "admin")
    return (
      <>
        <PageHead title={t("nav.users")} desc={t("settings.users.desc")} />
        <Card title={t("settings.users.list")}>
          <EmptyState kind="off" compact icon={Lock} title={t("settings.users.adminOnly")} desc={t("settings.users.adminOnlyD")} />
        </Card>
      </>
    );
  return <Accounts />;
}

function Accounts() {
  const t = useT();
  const q = useLoad(() => get<{ accounts: Acc[] }>("/api/accounts"));
  const [adding, setAdding] = useState(false);
  const [sel, setSel] = useState<Acc | null>(null);
  const [secret, setSecret] = useState<Secret>(null);
  const [note, setNote] = useState("");
  useExpire(note, () => setNote(""), OK_MS);
  useRefocus();
  const list = q.data?.accounts ?? [];
  return (
    <>
      <PageHead
        title={t("nav.users")}
        desc={t("settings.users.desc")}
        action={
          <button className="btn btn-primary" onClick={() => setAdding(true)}>
            <Plus size={18} aria-hidden="true" />
            {t("settings.users.add")}
          </button>
        }
      />
      <Card>
        <ActionNote note={note ? { tone: "ok", text: note } : null} />
        <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} empty={!!q.data && list.length === 0} emptyState={{ kind: "start", icon: UserPlus, title: t("empty.users.t"), desc: t("empty.users.d"), action: { label: t("settings.users.add"), icon: UserPlus, onClick: () => setAdding(true) } }} onRetry={q.reload}>
          <div className="tbl-wrap">
            <table className="tbl tbl-stack user-tbl">
              <caption className="sr">{t("settings.users.list")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("settings.users.col.user")}</th>
                  <th scope="col">{t("settings.users.role")}</th>
                  <th scope="col">{t("apps.col.status")}</th>
                  <th scope="col">2FA</th>
                  <th scope="col">{t("settings.users.col.last")}</th>
                  <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                </tr>
              </thead>
              <tbody>
                {list.map((u) => (
                  <tr key={u.name} className={u.disabled ? "row-off" : ""}>
                    <th scope="row">
                      <span className="user-cell">
                        <Avatar name={u.name} display={u.display_name} avatar={u.avatar} />
                        <span className="user-who">
                          <span className="user-name"><span className="wrap-any">{u.display_name || u.name}</span>{u.self && <Chip tone="info">{t("settings.users.you")}</Chip>}</span>
                          {u.display_name && <span className="small muted mono wrap-any">@{u.name}</span>}
                        </span>
                      </span>
                    </th>
                    <td data-label={t("settings.users.role")}>
                      {t(roleName(u.role))}
                      {u.access && <span className="small muted block" title={[...u.access.sites, ...u.access.dbs].join(", ")}>{owned(u.access, t)}</span>}
                    </td>
                    <td data-label={t("apps.col.status")}>
                      {u.disabled ? <Chip tone="bad">{t("settings.disabled")}</Chip> : u.must_change ? <Chip tone="warn">{t("settings.users.mustChange")}</Chip> : <Chip tone="ok">{t("settings.users.active")}</Chip>}
                    </td>
                    <td data-label="2FA"><Chip tone={u.totp_on ? "ok" : "warn"}>{t(u.totp_on ? "settings.users.on" : "settings.users.off")}</Chip></td>
                    <td data-label={t("settings.users.col.last")} className="user-activity">
                      {u.last_login ? fmtTime(u.last_login) : t("settings.users.neverLogin")}
                      {!!u.sessions && <span className="small muted block">{t("settings.users.sessions", { n: u.sessions })}</span>}
                    </td>
                    <td className="cell-end">
                      {u.self ? (
                        <a className="btn btn-sm" href="#/profil">{t("profile.mine")}<span className="sr">{t("settings.users.mineSr")}</span></a>
                      ) : (
                        <button className="btn btn-sm" onClick={() => setSel(u)}>{t("settings.users.manage")}<span className="sr"> {u.name}</span></button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="small muted">{t("settings.users.note")}</p>
        </State>
      </Card>
      {adding && (
        <AddAccount
          onClose={() => setAdding(false)}
          onDone={(r) => {
            setAdding(false);
            q.reload();
            if (!r.temp_password) return setNote(t("settings.users.createdOwn", { name: r.name }));
            setSecret({ title: t("settings.users.createdTitle", { name: r.name }), label: t("settings.users.tempPw"), value: r.temp_password ?? "", note: t("settings.users.createdNote") });
          }}
        />
      )}
      {sel && (
        <Manage
          acc={sel}
          onClose={() => setSel(null)}
          onChanged={(msg, sec) => {
            setSel(null);
            q.reload();
            if (sec) setSecret(sec);
            else setNote(msg);
          }}
        />
      )}
      {secret && <SecretDialog {...secret} onClose={() => setSecret(null)} />}
    </>
  );
}

const roleName = (role: string) => (role === "admin" ? "role.admin" : role === "operator" ? "role.operator" : "role.viewer");

/** What an operator may manage, short enough for a table cell; the names are in its title. */
const owned = (a: Access, t: ReturnType<typeof useT>) =>
  [a.sites.length ? t("settings.users.op.nSites", { n: a.sites.length }) : t("settings.users.op.nothing"), ...(a.dbs.length ? [t("settings.users.op.nDbs", { n: a.dbs.length })] : [])].join(", ");

function AddAccount({ onClose, onDone }: { onClose: () => void; onDone: (r: { name: string; temp_password?: string }) => void }) {
  const t = useT();
  const [name, setName] = useState("");
  const [role, setRole] = useState("viewer");
  const [access, setAccess] = useState<Access>({ sites: [], dbs: [] });
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  return (
    <Modal title={t("settings.users.add")} onClose={onClose}>
      <form
        className="stack"
        autoComplete="off"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr("");
          try {
            onDone(await post("/api/accounts", { name, ...roleBody(role, access), ...(pw ? { password: pw } : {}) }));
          } catch (x) {
            setErr(errText(x));
            setBusy(false);
          }
        }}
      >
        <Field label={t("login.user")} hint={t("settings.users.nameHint")}>
          {(id, dd) => <input id={id} aria-describedby={dd} className="mono" placeholder={t("settings.users.namePh")} maxLength={32} value={name} onChange={(e) => setName(e.target.value.toLowerCase())} pattern="[a-z][a-z0-9_\-]{2,31}" required data-autofocus spellCheck={false} />}
        </Field>
        <Field label={t("settings.users.role")} hint={t(role === "operator" ? "settings.users.op.hint" : role === "admin" ? "settings.users.adminHint" : "settings.users.roleHint")}>
          {(id, dd) => (
            <select id={id} aria-describedby={dd} value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="viewer">{t("role.viewer")}</option>
              <option value="operator">{t("role.operator")}</option>
              <option value="admin">{t("settings.users.adminAll")}</option>
            </select>
          )}
        </Field>
        {role === "operator" && <AccessPicker value={access} onChange={setAccess} />}
        <PasswordField value={pw} onChange={setPw} />
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>
            {t("common.cancel")}
          </button>
          <button className="btn btn-primary" disabled={busy || !name || (role === "operator" && access.sites.length === 0) || (pw !== "" && pw.length < 12)}>
            {busy ? t("settings.creating") : t("settings.users.createAcc")}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function Manage({ acc, onClose, onChanged }: { acc: Acc; onClose: () => void; onChanged: (msg: string, secret?: Secret) => void }) {
  const t = useT();
  const [role, setRole] = useState(acc.role);
  const [access, setAccess] = useState<Access>(acc.access ?? { sites: [], dbs: [] });
  const same = role === acc.role && (role !== "operator" || sameAccess(access, acc.access ?? { sites: [], dbs: [] }));
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [del, setDel] = useState(false);
  const off = useStep();
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setErr("");
    try {
      await fn();
    } catch (x) {
      setErr(errText(x));
      setBusy(false);
    }
  };
  const base = `/api/accounts/${acc.name}` as const;
  return (
    <Modal title={t("settings.users.manageTitle", { name: acc.name })} onClose={onClose}>
      <div className="stack user-manage">
        <p className="small muted">{t("settings.users.created", { time: fmtTime(acc.created) })}</p>
        {err && <Alert>{err}</Alert>}
        <Field label={t("settings.users.role")} hint={t(role === "operator" ? "settings.users.op.hint" : role === "admin" ? "settings.users.adminHint" : "settings.users.roleHint")}>
          {(id, dd) => (
            <select id={id} aria-describedby={dd} value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="viewer">{t("role.viewer")}</option>
              <option value="operator">{t("role.operator")}</option>
              <option value="admin">{t("role.admin")}</option>
            </select>
          )}
        </Field>
        {role === "operator" && <AccessPicker value={access} onChange={setAccess} />}
        <div className="set-row">
          <p className="small muted">{t("settings.users.roleHint2")}</p>
          <button className="btn btn-primary" disabled={busy || same || (role === "operator" && access.sites.length === 0)} onClick={() => run(async () => { await post(`${base}/role`, roleBody(role, access)); onChanged(t("settings.users.roleChanged", { name: acc.name })); })}>
            {t("settings.users.saveRole")}
          </button>
        </div>
        <ResetPassword busy={busy} run={run} base={base} acc={acc} onChanged={onChanged} />
        <Part title="2FA" desc={t(acc.totp_on ? "settings.users.2faOnNote" : "settings.users.2faOffNote")}>
          {acc.totp_on && !off.open && <button className="btn" ref={off.back ? focusIn : undefined} disabled={busy} onClick={off.show}>{t("settings.users.2faOffGo")}</button>}
        </Part>
        {acc.totp_on && off.open && (
          <div className="stack sched" ref={focusIn} tabIndex={-1}>
            <p>{t("settings.users.2faOffBody", { name: acc.name })}</p>
            <div className="row-end">
              <button className="btn" onClick={off.hide}>{t("common.cancel")}</button>
              <button className="btn btn-danger" disabled={busy} onClick={() => run(async () => { await post(`${base}/2fa-off`, {}); onChanged(t("settings.users.2faOffDone", { name: acc.name })); })}>
                {t("settings.users.2faOffGo")}
              </button>
            </div>
          </div>
        )}
        <Part title={t("settings.users.access")} desc={t(acc.disabled ? "settings.users.enableNote" : "settings.users.disableNote")}>
          <button className="btn" disabled={busy} onClick={() => run(async () => { await post(`${base}/${acc.disabled ? "enable" : "disable"}`, {}); onChanged(t(acc.disabled ? "settings.users.nowEnabled" : "settings.users.nowDisabled", { name: acc.name })); })}>
            {t(acc.disabled ? "settings.users.enableAcc" : "settings.users.disableAcc")}
          </button>
        </Part>
        <Part title={t("settings.users.delete")} desc={t("settings.users.deleteBody")}>
          <button className="btn btn-danger-ghost" disabled={busy} onClick={() => setDel(true)}>{t("settings.users.delete")}</button>
        </Part>
      </div>
      {del && (
        <ConfirmDialog
          title={t("settings.users.deleteTitle", { name: acc.name })}
          word={acc.name}
          verb={t("settings.users.delete")}
          body={<p>{t("settings.users.deleteBody")}</p>}
          onClose={() => setDel(false)}
          onConfirm={async () => {
            await post(`${base}/remove`, { confirm: acc.name });
            setDel(false);
            onChanged(t("settings.users.deleted", { name: acc.name }));
          }}
        />
      )}
    </Modal>
  );
}

/** One thing that can be done with an account: what it means on the left, its button on the right. */
function Part({ title, desc, children }: { title: string; desc: string; children: ReactNode }) {
  return (
    <div className="set-row user-part">
      <div>
        <h3 className="h3">{title}</h3>
        <p className="small muted">{desc}</p>
      </div>
      {children}
    </div>
  );
}

function PasswordField({ value, onChange, label }: { value: string; onChange: (v: string) => void; label?: string }) {
  const t = useT();
  const [show, setShow] = useState(false);
  const gen = () => {
    const a = new Uint8Array(18);
    crypto.getRandomValues(a);
    onChange(btoa(String.fromCharCode(...a)).replace(/[+/=]/g, "x").slice(0, 20));
    setShow(true);
  };
  return (
    <Field label={label ?? t("settings.users.tempOpt")} hint={value ? (value.length < 12 ? t("settings.users.pwHint.short", { len: value.length }) : t("settings.users.pwHint.ok")) : t("settings.users.pwHint.empty")}>
      {(id, dd) => (
        <div className="row">
          <input id={id} aria-describedby={dd} className="mono" type={show ? "text" : "password"} autoComplete="new-password" placeholder={t("settings.users.pwPh")} maxLength={256} value={value} onChange={(e) => onChange(e.target.value)} />
          <button type="button" className="btn" onClick={() => setShow((v) => !v)} aria-pressed={show}>{show ? t("settings.users.hide") : t("settings.users.show")}</button>
          <button type="button" className="btn" onClick={gen}>{t("settings.users.random")}</button>
        </div>
      )}
    </Field>
  );
}

function ResetPassword({ busy, run, base, acc, onChanged }: { busy: boolean; run: (fn: () => Promise<void>) => void; base: string; acc: Acc; onChanged: (msg: string, secret?: Secret) => void }) {
  const t = useT();
  const step = useStep();
  const [pw, setPw] = useState("");
  if (!step.open)
    return (
      <Part title={t("settings.users.pw")} desc={t("settings.users.pwNote")}>
        <button className="btn" ref={step.back ? focusIn : undefined} disabled={busy} onClick={step.show}>{t("settings.users.reset")}</button>
      </Part>
    );
  return (
    <div className="stack sched" ref={focusIn} tabIndex={-1}>
      <PasswordField value={pw} onChange={setPw} label={t("settings.users.tempOptNew")} />
      <p className="small muted">{t("settings.users.resetNote")}</p>
      <div className="row-end">
        <button className="btn" onClick={() => { step.hide(); setPw(""); }}>{t("common.cancel")}</button>
        <button className="btn btn-primary" disabled={busy || (pw !== "" && pw.length < 12)} onClick={() => run(async () => {
          const r = await post<{ temp_password?: string }>(`${base}/reset` as `/api/accounts/${string}/reset`, pw ? { password: pw } : {});
          if (!r.temp_password) return onChanged(t("settings.users.resetOwn", { name: acc.name }));
          onChanged("", { title: t("settings.users.resetTitle", { name: acc.name }), label: t("settings.users.tempPw"), value: r.temp_password, note: t("settings.users.resetNote") });
        })}>{t("settings.users.reset")}</button>
      </div>
    </div>
  );
}
