import { useEffect, useState } from "react";
import { Lock, Plus, UserPlus } from "lucide-react";
import { errText, fmtTime, get, getRole, post } from "../api";
import { goTab } from "../route";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, Field, Modal, PageHead, State, TabPanel, Tabs, useLoad } from "../ui";
import { SecretDialog } from "./DbUsers";
import { Avatar } from "../features/profile/avatar";
import { ActionNote } from "../features/ui/ActionNote";
import { OK_MS, useExpire, useNoteExpire } from "../features/ui/useExpire";
import { useRefocus } from "../features/ui/useRefocus";
import { focusIn, useStep } from "../features/ui/useStep";
import { AccessPicker, nothingPicked, roleBody, sameAccess, type Access } from "../features/accounts/AccessPicker";
import { Part } from "../features/accounts/Part";
import { picksAccess, ROLES, roleTitle, type Role } from "../features/roles/model";
import type { Note } from "../features/roles/RoleDialogs";
import { RolePage } from "../features/roles/RolePage";
import { RolesCard } from "../features/roles/RolesCard";
import { t as tr, useT } from "../i18n";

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

/** `sub`: the tab; `tab`: the role whose page is open (#/pengguna/peran/<id>). */
export default function Users({ sub = "", tab = "" }: { sub?: string; tab?: string }) {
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
  return <Pages roles={sub === "peran"} role={sub === "peran" ? tab : ""} />;
}

function Pages({ roles, role }: { roles: boolean; role: string }) {
  const t = useT();
  const [adding, setAdding] = useState(false);
  /** The account whose settings open on the tab Akun: pressed where a role cannot be deleted because of it. */
  const [wanted, setWanted] = useState("");
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const toAccount = (name: string) => { setWanted(name); setNote(null); location.hash = "#/pengguna"; };
  if (role) return <RolePage key={role} id={role} note={note} say={setNote} onAccount={toAccount} />;
  const view = roles ? "peran" : "akun";
  return (
    <>
      <PageHead
        title={t("nav.users")}
        desc={t("settings.users.desc")}
        action={
          <button className="btn btn-primary" onClick={() => setAdding(true)}>
            <Plus size={18} aria-hidden="true" />
            {t(roles ? "roles.add" : "settings.users.add")}
          </button>
        }
      />
      <Tabs tabs={[{ id: "akun", label: t("roles.tab.accounts") }, { id: "peran", label: t("settings.users.role") }]} value={view} onChange={(id) => { setNote(null); goTab(id === "akun" ? "#/pengguna" : `#/pengguna/${id}`); }} label={t("roles.tabs")} />
      <TabPanel id={view}>
        {roles ? <RolesCard note={note} say={setNote} adding={adding} setAdding={setAdding} onAccount={toAccount} /> : <Accounts adding={adding} setAdding={setAdding} wanted={wanted} onOpened={() => setWanted("")} />}
      </TabPanel>
    </>
  );
}

function Accounts({ adding, setAdding, wanted, onOpened }: { adding: boolean; setAdding: (on: boolean) => void; wanted: string; onOpened: () => void }) {
  const t = useT();
  const q = useLoad(async () => {
    const [a, r] = await Promise.all([get<{ accounts: Acc[] }>("/api/accounts"), get<{ roles?: Role[] }>(ROLES).catch(() => null)]); // without the names of the roles the accounts can still be read
    return { accounts: a.accounts, roles: r?.roles ?? [] };
  });
  const [sel, setSel] = useState<Acc | null>(null);
  const roles = q.data?.roles ?? [];
  useEffect(() => {
    const u = wanted && q.data?.accounts.find((x) => x.name === wanted);
    if (!u) return;
    setSel(u);
    onOpened();
  }, [wanted, q.data, onOpened]);
  const [secret, setSecret] = useState<Secret>(null);
  const [note, setNote] = useState("");
  useExpire(note, () => setNote(""), OK_MS);
  useRefocus();
  const list = q.data?.accounts ?? [];
  return (
    <>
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
                {list.map((u) => {
                  const roleOff = roles.find((r) => r.id === u.role)?.on === false;
                  return (
                  <tr key={u.name} className={u.disabled || roleOff ? "row-off" : ""}>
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
                      <span className="wrap-any">{roleName(u.role, roles)}</span>
                      {u.access && <span className="small muted block" title={[...u.access.sites, ...u.access.dbs].join(", ")}>{owned(u.access, t)}</span>}
                    </td>
                    <td data-label={t("apps.col.status")}>
                      {u.disabled ? <Chip tone="bad">{t("settings.disabled")}</Chip> : roleOff ? <Chip tone="bad">{t("roles.acc.off")}</Chip> : u.must_change ? <Chip tone="warn">{t("settings.users.mustChange")}</Chip> : <Chip tone="ok">{t("settings.users.active")}</Chip>}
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
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="small muted">{t("settings.users.note")}</p>
        </State>
      </Card>
      {adding && (
        <AddAccount
          roles={roles}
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
          key={sel.name}
          acc={sel}
          roles={roles}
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

const roleName = (id: string, roles: Role[]) => {
  const r = roles.find((x) => x.id === id);
  return r ? roleTitle(r) : tr(id === "admin" ? "role.admin" : id === "operator" ? "role.operator" : "role.viewer"); // the list of roles could not be read
};

/** Roles that are on, and the one the account has now. Below it what the chosen role is for, in the words of its description. */
function RoleField({ value, now, roles, onChange }: { value: string; /** the role that is saved */ now?: string; roles: Role[]; onChange: (id: string) => void }) {
  const t = useT();
  const shown = roles.filter((r) => r.on || r.id === now);
  const r = roles.find((x) => x.id === value);
  const hint = value === "admin" ? t("settings.users.adminHint") : value === "viewer" ? t("settings.users.roleHint") : r?.on === false ? t("roles.acc.hintOff") : r?.desc || t("roles.acc.hint");
  return (
    <Field label={t("settings.users.role")} hint={hint}>
      {(id, dd) => (
        <select id={id} aria-describedby={dd} value={value} onChange={(e) => onChange(e.target.value)}>
          {shown.map((x) => <option key={x.id} value={x.id}>{x.on ? roleTitle(x) : t("roles.acc.optOff", { name: roleTitle(x) })}</option>)}
          {!r && <option value={value}>{roleName(value, roles)}</option>}
        </select>
      )}
    </Field>
  );
}

/** What an account may manage, short enough for a table cell; the names are in its title. */
const owned = (a: Access, t: ReturnType<typeof useT>) =>
  [a.sites.length ? t("settings.users.op.nSites", { n: a.sites.length }) : t("settings.users.op.nothing"), ...(a.dbs.length ? [t("settings.users.op.nDbs", { n: a.dbs.length })] : [])].join(", ");

function AddAccount({ roles, onClose, onDone }: { roles: Role[]; onClose: () => void; onDone: (r: { name: string; temp_password?: string }) => void }) {
  const t = useT();
  const [name, setName] = useState("");
  const [role, setRole] = useState("viewer");
  const [access, setAccess] = useState<Access>({ sites: [], dbs: [] });
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const chosen = roles.find((r) => r.id === role);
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
            onDone(await post("/api/accounts", { name, ...roleBody(role, access, chosen), ...(pw ? { password: pw } : {}) }));
          } catch (x) {
            setErr(errText(x));
            setBusy(false);
          }
        }}
      >
        <Field label={t("login.user")} hint={t("settings.users.nameHint")}>
          {(id, dd) => <input id={id} aria-describedby={dd} className="mono" placeholder={t("settings.users.namePh")} maxLength={32} value={name} onChange={(e) => setName(e.target.value.toLowerCase())} pattern="[a-z][a-z0-9_\-]{2,31}" required data-autofocus spellCheck={false} />}
        </Field>
        <RoleField value={role} roles={roles} onChange={setRole} />
        {picksAccess(role) && <AccessPicker value={access} onChange={setAccess} role={chosen} />}
        <PasswordField value={pw} onChange={setPw} />
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>
            {t("common.cancel")}
          </button>
          <button className="btn btn-primary" disabled={busy || !name || nothingPicked(role, access, chosen) || (pw !== "" && pw.length < 12)}>
            {busy ? t("settings.creating") : t("settings.users.createAcc")}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function Manage({ acc, roles, onClose, onChanged }: { acc: Acc; roles: Role[]; onClose: () => void; onChanged: (msg: string, secret?: Secret) => void }) {
  const t = useT();
  const [role, setRole] = useState(acc.role);
  const [access, setAccess] = useState<Access>(acc.access ?? { sites: [], dbs: [] });
  const chosen = roles.find((r) => r.id === role);
  const same = role === acc.role && (!picksAccess(role) || sameAccess(access, acc.access ?? { sites: [], dbs: [] }));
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
        <RoleField value={role} now={acc.role} roles={roles} onChange={setRole} />
        {picksAccess(role) && <AccessPicker value={access} onChange={setAccess} role={chosen} />}
        <div className="set-row">
          <p className="small muted">{t("settings.users.roleHint2")}</p>
          <button className="btn btn-primary" disabled={busy || same || nothingPicked(role, access, chosen)} onClick={() => run(async () => { await post(`${base}/role`, roleBody(role, access, chosen)); onChanged(t("settings.users.roleChanged", { name: acc.name })); })}>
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
