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
import { needs, picksAccess, newRole, roleDesc, ROLES, roleTitle, type Role } from "../features/roles/model";
import { RightsFold } from "../features/roles/RightsFold";
import type { Note } from "../features/roles/RoleDialogs";
import { NewRolePage, RolePage } from "../features/roles/RolePage";
import { RolesCard } from "../features/roles/RolesCard";
import { useT } from "../i18n";

interface Acc {
  name: string;
  role: string;
  /** Of a role that an admin made. */
  role_name?: string;
  role_seed?: string;
  role_on?: boolean;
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

/** `sub`: the tab; `tab`: the role whose page is open (#/pengguna/peran/<id>), or the one a new role starts from (#/pengguna/peran-baru/<id>). */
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
  return <Pages sub={sub} role={tab} />;
}

function Pages({ sub, role }: { sub: string; role: string }) {
  const t = useT();
  const [adding, setAdding] = useState(false);
  /** The account whose settings open on the tab Akun: pressed where a role cannot be deleted because of it. */
  const [wanted, setWanted] = useState("");
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const toAccount = (name: string) => { setWanted(name); setNote(null); location.hash = "#/pengguna"; };
  if (sub === "peran-baru") return <NewRolePage key={role} from={role} note={note} say={setNote} />;
  const roles = sub === "peran";
  if (roles && role) return <RolePage key={role} id={role} note={note} say={setNote} onAccount={toAccount} onStay={() => setWanted("")} />;
  const view = roles ? "peran" : "akun";
  const plus = <Plus size={18} aria-hidden="true" />;
  return (
    <>
      <PageHead
        title={t("nav.users")}
        desc={t("settings.users.desc")}
        action={roles ? <a className="btn btn-primary" href={newRole()} onClick={() => setNote(null)}>{plus}{t("roles.add")}</a> : <button className="btn btn-primary" onClick={() => setAdding(true)}>{plus}{t("settings.users.add")}</button>}
      />
      <Tabs tabs={[{ id: "akun", label: t("roles.tab.accounts") }, { id: "peran", label: t("settings.users.role") }]} value={view} onChange={(id) => { setNote(null); goTab(id === "akun" ? "#/pengguna" : `#/pengguna/${id}`); }} label={t("roles.tabs")} />
      <TabPanel id={view}>
        {roles ? <RolesCard note={note} /> : <Accounts adding={adding} setAdding={setAdding} wanted={wanted} onOpened={() => setWanted("")} />}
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
                  const mine = roles.find((r) => r.id === u.role);
                  const has = u.access ? owned(u.access, t, mine) : "";
                  const roleOff = (mine?.on ?? u.role_on) === false;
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
                      <span className="wrap-any">{roleName(u.role, roles, u)}</span>
                      {has && <span className="small muted block" title={[...u.access!.sites, ...u.access!.dbs].join(", ")}>{has}</span>}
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
          names={list.map((u) => u.name)}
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

/** `acc`: says the name of its role itself, for when the list of roles could not be read. */
const roleName = (id: string, roles: Role[], acc?: Acc) => roleTitle(roles.find((r) => r.id === id) ?? { id, name: acc?.role_name ?? "", seed: acc?.role_seed ?? "" });

/** Roles that are on, and the one the account has now. Below it what the chosen role is for, in the words of its description. */
function RoleField({ value, acc, roles, onChange }: { value: string; /** the account, with the role that is saved */ acc?: Acc; roles: Role[]; onChange: (id: string) => void }) {
  const t = useT();
  const shown = roles.filter((r) => r.on || r.id === acc?.role);
  const r = roles.find((x) => x.id === value);
  const hint = value === "admin" ? t("settings.users.adminHint") : value === "viewer" ? t("settings.users.roleHint") : r?.on === false ? t("roles.acc.hintOff") : (r && roleDesc(r)) || t("roles.acc.hint");
  return (
    <>
      <Field label={t("settings.users.role")} hint={hint}>
        {(id, dd) => (
          <select id={id} aria-describedby={dd} value={value} onChange={(e) => onChange(e.target.value)}>
            {shown.map((x) => <option key={x.id} value={x.id}>{x.on ? roleTitle(x) : t("roles.acc.optOff", { name: roleTitle(x) })}</option>)}
            {!r && <option value={value}>{roleName(value, roles, acc)}</option>}
          </select>
        )}
      </Field>
      {/* Admin and Read-only are said in full by the sentence above. */}
      {r && !r.fixed && <RightsFold role={r} />}
    </>
  );
}

/** What an account may manage, short enough for a table cell; the names are in its title. Nothing about sites when its role has nothing to do with them. */
const owned = (a: Access, t: ReturnType<typeof useT>, role?: Role) =>
  [...(a.sites.length ? [t("settings.users.op.nSites", { n: a.sites.length })] : role && needs(role).sites ? [t("settings.users.op.nothing")] : []), ...(a.dbs.length ? [t("settings.users.op.nDbs", { n: a.dbs.length })] : [])].join(", ");

/** The same rules as the server: NameRE in internal/accounts and ValidProfile in internal/auth. */
const NAME_CHARS = /^[a-z][a-z0-9_-]*$/;
const FULL_BAD = /[<>\p{Cc}]/u;
const MIN_NAME = 3;
const MIN_PW = 12;

function AddAccount({ roles, names, onClose, onDone }: { roles: Role[]; /** accounts that are there already */ names: string[]; onClose: () => void; onDone: (r: { name: string; temp_password?: string }) => void }) {
  const t = useT();
  const [name, setName] = useState("");
  const [full, setFull] = useState("");
  const [role, setRole] = useState("viewer");
  const [access, setAccess] = useState<Access>({ sites: [], dbs: [] });
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const chosen = roles.find((r) => r.id === role);
  // Wrong: it cannot become right by typing on. Too short is only not finished yet, so that gets no red border while typing.
  const wrong = name === "" || busy ? "" : !NAME_CHARS.test(name) ? t("settings.users.nameBad") : names.includes(name) ? t("settings.users.nameTaken", { name }) : "";
  const short = name !== "" && name.length < MIN_NAME;
  const fullBad = FULL_BAD.test(full);
  const picks = nothingPicked(role, access, chosen);
  const lacks = [
    ...(wrong || short || !name ? [t(wrong ? "settings.users.lack.nameOther" : "settings.users.lack.name")] : []),
    ...(fullBad ? [t("settings.users.lack.full")] : []),
    ...(pw !== "" && pw.length < MIN_PW ? [t("settings.users.lack.pw")] : []),
    ...(picks ? [t(`roles.pick.lack.${picks}`)] : []),
  ];
  return (
    <Modal title={t("settings.users.add")} onClose={onClose} wide>
      <form
        className="stack"
        autoComplete="off"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr("");
          try {
            onDone(await post("/api/accounts", { name, ...(full.trim() ? { display_name: full.trim() } : {}), ...roleBody(role, access, chosen), ...(pw ? { password: pw } : {}) }));
          } catch (x) {
            setErr(errText(x));
            setBusy(false);
          }
        }}
      >
        <div className="grid2">
          <Field label={t("login.user")} bad={!!wrong} hint={wrong || (short ? t("settings.users.nameShort", { len: name.length }) : `${name ? "" : `${t("roles.required")} `}${t("settings.users.nameHint")}`)}>
            {(id, dd) => <input id={id} aria-describedby={dd} aria-invalid={!!wrong} className="mono" placeholder={t("settings.users.namePh")} maxLength={32} value={name} onChange={(e) => setName(e.target.value.toLowerCase())} required data-autofocus autoCapitalize="none" spellCheck={false} />}
          </Field>
          <Field label={t("settings.users.full")} bad={fullBad} hint={t(fullBad ? "settings.users.fullBad" : "settings.users.fullHint")}>
            {(id, dd) => <input id={id} aria-describedby={dd} aria-invalid={fullBad} placeholder={t("settings.users.fullPh")} maxLength={40} value={full} onChange={(e) => setFull(e.target.value)} />}
          </Field>
        </div>
        <PasswordField value={pw} onChange={setPw} />
        <RoleField value={role} roles={roles} onChange={setRole} />
        {picksAccess(role) && <AccessPicker value={access} onChange={setAccess} role={chosen} lacks={!!picks} />}
        <div className="modal-foot">
          {err && <Alert>{err}</Alert>}
          <p id="acc-state" className="small" role="status">{lacks.length > 0 ? t("roles.lacks", { what: lacks.join(", ") }) : t("settings.users.ready", { name: roleName(role, roles) })}</p>
          <div className="row-end">
            <button type="button" className="btn" onClick={onClose}>
              {t("common.cancel")}
            </button>
            <button className="btn btn-primary" aria-describedby="acc-state" disabled={busy || lacks.length > 0}>
              {busy ? t("settings.creating") : t("settings.users.createAcc")}
            </button>
          </div>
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
  const picks = nothingPicked(role, access, chosen);
  return (
    <Modal title={t("settings.users.manageTitle", { name: acc.name })} onClose={onClose} wide>
      <div className="stack user-manage">
        <p className="small muted">{t("settings.users.created", { time: fmtTime(acc.created) })}</p>
        {err && <Alert>{err}</Alert>}
        <RoleField value={role} acc={acc} roles={roles} onChange={setRole} />
        {picksAccess(role) && <AccessPicker value={access} onChange={setAccess} role={chosen} lacks={!!picks} />}
        <div className="set-row">
          <p id="acc-role-state" className="small muted">{t(same ? "roles.clean" : "settings.users.roleHint2")}</p>
          <button className="btn btn-primary" aria-describedby="acc-role-state" disabled={busy || same || !!picks} onClick={() => run(async () => { await post(`${base}/role`, roleBody(role, access, chosen)); onChanged(t("settings.users.roleChanged", { name: acc.name })); })}>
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
    <Field label={label ?? t("settings.users.tempOpt")} hint={value ? (value.length < MIN_PW ? t("settings.users.pwHint.short", { len: value.length }) : t("settings.users.pwHint.ok")) : t("settings.users.pwHint.empty")}>
      {(id, dd) => (
        <div className="row pw-row">
          <input id={id} aria-describedby={dd} className="mono" type={show ? "text" : "password"} autoComplete="new-password" placeholder={t("login.pw.ph")} maxLength={256} value={value} onChange={(e) => onChange(e.target.value)} />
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
        <button className="btn btn-primary" disabled={busy || (pw !== "" && pw.length < MIN_PW)} onClick={() => run(async () => {
          const r = await post<{ temp_password?: string }>(`${base}/reset` as `/api/accounts/${string}/reset`, pw ? { password: pw } : {});
          if (!r.temp_password) return onChanged(t("settings.users.resetOwn", { name: acc.name }));
          onChanged("", { title: t("settings.users.resetTitle", { name: acc.name }), label: t("settings.users.tempPw"), value: r.temp_password, note: t("settings.users.resetNote") });
        })}>{t("settings.users.reset")}</button>
      </div>
    </div>
  );
}
