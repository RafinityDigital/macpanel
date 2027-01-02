import { useState } from "react";
import { Copy, UserPlus } from "lucide-react";
import { fmtTime, get, post } from "../api";
import type { PostUrl } from "../api.gen";
import { t as tr, useT } from "../i18n";
import { OK_MS, useExpire } from "../features/ui/useExpire";
import { useOnceGuard } from "../features/ui/useOnceGuard";
import { useServices } from "../data";
import { ENGINES, engineOff } from "../features/db/engines";
import { Alert, Card, ConfirmDialog, Field, Form, FormEnd, Modal, Send, State, Tag, typedAgain, unless, useLoad, useReply } from "../ui";

const PRIV_LABEL: Record<string, string> = {
  get ro() {
    return tr("db.priv.ro");
  },
  get rw() {
    return tr("db.priv.rw");
  },
  get all() {
    return tr("db.priv.all");
  },
};
const ENGINE_LABEL: Record<string, string> = { mariadb: "MariaDB", mysql: "MySQL", pgsql: "PostgreSQL" };

/** Shows a secret once (a random password). As long as it has not been copied, a touch outside the dialog and Escape only warn. */
export function SecretDialog({ title, label, value, note, onClose }: { title: string; label: string; value: string; note?: string; onClose: () => void }) {
  const t = useT();
  const [msg, setMsg] = useState("");
  const once = useOnceGuard(onClose);
  return (
    <Modal title={title} onClose={once.tryClose}>
      <div className="stack">
        <Alert tone="warn">{t("db.secret.once")}</Alert>
        <span className="field-label">{label}</span>
        <div className="row">
          <code className="mono" style={{ wordBreak: "break-all" }}>{value}</code>
          <button
            className="btn btn-ghost btn-icon"
            data-autofocus
            aria-label={t("db.copy", { label })}
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(value);
                once.onCopied();
                setMsg(t("db.copied"));
              } catch {
                setMsg(t("db.copyFail"));
              }
            }}
          >
            <Copy size={16} aria-hidden="true" />
          </button>
        </div>
        {msg && <p className="small muted" role="status">{msg}</p>}
        {once.warn && <Alert>{t("settings.once.unsaved")}</Alert>}
        {note && <p className="small muted">{note}</p>}
        <div className="row-end">
          <button className="btn btn-primary" onClick={onClose}>
            {t("db.saved")}
          </button>
        </div>
      </div>
    </Modal>
  );
}

const PW_SAID = ["err.databases.password_12100_characters_letters", "err.common.invalid_password"];
/** dbPwRE in internal/databases/users.go: a sign that is not allowed is said at once, too short only when the field is left. */
const pwCheck = (pw: string) => {
  const signs = /^[A-Za-z0-9._+=:,@%^-]*$/.test(pw);
  return { need: pw === "", err: !signs ? tr("db.pw.signs") : unless(pw, pw.length >= 12, tr("db.pw.short")), late: signs };
};

/** Dialog to change a password: random or your own choice, with the name typed again. */
export function PasswordDialog({ title, word, hint, onClose, onSubmit }: { title: string; word: string; hint?: string; onClose: () => void; onSubmit: (password: string | undefined) => Promise<void> }) {
  const t = useT();
  const [typed, setTyped] = useState("");
  const [own, setOwn] = useState(false);
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const said = useReply<"pw">(own ? { pw: PW_SAID } : {});
  const submit = async () => {
    setBusy(true);
    said.clear();
    try {
      await onSubmit(own ? pw : undefined);
    } catch (x) {
      said.fail(x);
      setBusy(false);
    }
  };
  return (
    <Modal title={title} onClose={onClose}>
      <Form className="stack" onSubmit={submit} autoComplete="off">
        {hint && <p className="small muted">{hint}</p>}
        <div className="seg" role="group" aria-label={t("db.pw.source")}>
          <button type="button" className={`seg-btn ${!own ? "on" : ""}`} aria-pressed={!own} onClick={() => setOwn(false)}>
            {t("db.pw.random")}
          </button>
          <button type="button" className={`seg-btn ${own ? "on" : ""}`} aria-pressed={own} onClick={() => setOwn(true)}>
            {t("db.pw.own")}
          </button>
        </div>
        {own && (
          <Field label={t("db.pw.new")} hint={t("db.pw.rule")} {...pwCheck(pw)} reply={said.at("pw")}>
            {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} type="password" autoComplete="new-password" placeholder={t("db.pw.ph")} maxLength={100} value={pw} onChange={(e) => setPw(e.target.value)} required />}
          </Field>
        )}
        <Field label={t("db.pw.confirm", { word })} {...typedAgain(typed, word)}>{(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" placeholder={word} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} required />}</Field>
        {said.rest && <Alert>{said.rest}</Alert>}
        <FormEnd>
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send tone="danger" busy={busy}>{busy ? t("db.saving") : t("db.pw.change")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}

// ---------- user database per database ----------
interface DbUser {
  user: string;
  host: string;
  privs: string;
  primary: boolean;
  created?: number;
}
type Secret = { title: string; label: string; value: string; note?: string } | null;

export function DbUsersSection({ engine, name }: { engine: string; name: string }) {
  const t = useT();
  const base = `/api/db/${engine}/${name}/dbusers` as const;
  const q = useLoad(() => get<{ users: DbUser[]; port: number }>(base), [engine, name]);
  const [adding, setAdding] = useState(false);
  const [pwFor, setPwFor] = useState<string | null>(null);
  const [privFor, setPrivFor] = useState<DbUser | null>(null);
  const [delFor, setDelFor] = useState<string | null>(null);
  const [secret, setSecret] = useState<Secret>(null);
  const [note, setNote] = useState("");
  const port = q.data?.port ?? 0;
  return (
    <div className="stack">
      <div className="row-end" style={{ justifyContent: "space-between" }}>
        <h3 className="h3">{t("db.users.title")}</h3>
        <button className="btn" onClick={() => setAdding(true)}>
          {t("db.users.add")}
        </button>
      </div>
      <p className="small muted">
        {t("db.users.intro", { port: port ? `:${port}` : "" })}
      </p>
      {note && <Alert tone="ok">{note}</Alert>}
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload} empty={!!q.data && q.data.users.length === 0} emptyState={{ kind: "start", compact: true, icon: UserPlus, title: t("empty.dbusers.t"), desc: t("empty.dbusers.d"), action: { label: t("db.users.add"), icon: UserPlus, onClick: () => setAdding(true) } }}>
        <ul className="list">
          {q.data?.users.map((u) => (
            <li key={u.user} className="list-row">
              <div>
                <p className="mono">{u.user}</p>
                <p className="small muted">
                  {u.primary ? t("db.users.primary") : t("db.users.created", { time: u.created ? fmtTime(u.created) : "-" })} · {u.host}
                </p>
              </div>
              <div className="row">
                <Tag>{PRIV_LABEL[u.privs] ?? u.privs}</Tag>
                {!u.primary && (
                  <>
                    <button className="btn" onClick={() => setPwFor(u.user)}>
                      {t("db.users.pwBtn")}<span className="sr"> {u.user}</span>
                    </button>
                    <button className="btn" onClick={() => setPrivFor(u)}>
                      {t("db.users.privBtn")}<span className="sr"> {u.user}</span>
                    </button>
                    <button className="btn btn-danger-ghost" onClick={() => setDelFor(u.user)}>
                      {t("db.users.delBtn")}<span className="sr"> {u.user}</span>
                    </button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      </State>
      {adding && (
        <AddUser
          base={base}
          onClose={() => setAdding(false)}
          onDone={(r) => {
            setAdding(false);
            q.reload();
            if (r.password) setSecret({ title: t("db.users.createdTitle", { user: r.user }), label: t("db.pw.label"), value: r.password, note: t("db.users.createdNote", { port: r.port, name }) });
            else setNote(t("db.users.createdOwn", { user: r.user }));
          }}
        />
      )}
      {pwFor && (
        <PasswordDialog
          title={t("db.users.pwTitle", { user: pwFor })}
          word={pwFor}
          hint={t("db.users.pwHint")}
          onClose={() => setPwFor(null)}
          onSubmit={async (p) => {
            const r = await post<{ password?: string }>(`${base}/${pwFor}/passwd`, p ? { password: p } : {});
            const u = pwFor;
            setPwFor(null);
            if (r.password) setSecret({ title: t("db.users.pwChanged", { user: u }), label: t("db.pw.new"), value: r.password });
            else setNote(t("db.users.pwChangedNote", { user: u }));
          }}
        />
      )}
      {privFor && (
        <PrivDialog
          user={privFor}
          onClose={() => setPrivFor(null)}
          onSubmit={async (p) => {
            await post(`${base}/${privFor.user}/privs`, { privs: p });
            setNote(t("db.users.privSet", { user: privFor.user, priv: PRIV_LABEL[p] }));
            setPrivFor(null);
            q.reload();
          }}
        />
      )}
      {delFor && (
        <ConfirmDialog
          title={t("db.users.delTitle", { user: delFor })}
          word={delFor}
          verb={t("db.users.delVerb")}
          body={<p>{t("db.users.delBody")}</p>}
          onClose={() => setDelFor(null)}
          onConfirm={async () => {
            await post(`${base}/${delFor}/remove`, { confirm: delFor });
            setNote(t("db.users.deleted", { user: delFor }));
            setDelFor(null);
            q.reload();
          }}
        />
      )}
      {secret && <SecretDialog {...secret} onClose={() => setSecret(null)} />}
    </div>
  );
}

function AddUser({ base, onClose, onDone }: { base: PostUrl; onClose: () => void; onDone: (r: { user: string; password?: string; port: number }) => void }) {
  const t = useT();
  const [user, setUser] = useState("");
  const [privs, setPrivs] = useState("ro");
  const [own, setOwn] = useState(false);
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const said = useReply<"user" | "pw">({ user: ["err.databases.user_lowercase_letters_digits", "err.databases.invalid_user_name", "lab.dbusers.user_already_exists", "lab.dbusers.user_name_already_exists_server", "lab.dbusers.role_name_already_exists_server", "lab.dbcore.name_reserved"], ...(own && { pw: PW_SAID }) });
  const submit = async () => {
    setBusy(true);
    said.clear();
    try {
      onDone(await post(base, { user, privs, ...(own ? { password: pw } : {}) }));
    } catch (x) {
      said.fail(x);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("db.users.addTitle")} onClose={onClose}>
      <Form className="stack" onSubmit={submit} autoComplete="off">
        <Field label={t("db.users.name")} hint={t("db.users.nameHint")} need={!user} err={unless(user, /^[a-z][a-z0-9_]{2,31}$/, t("db.users.nameHint"))} late={/^[a-z][a-z0-9_]?$/.test(user)} reply={said.at("user")}>
          {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" placeholder="app_user" maxLength={32} value={user} onChange={(e) => setUser(e.target.value.toLowerCase())} required data-autofocus spellCheck={false} />}
        </Field>
        <Field label={t("db.users.access")} hint={t("db.users.accessHint")}>
          {(id, dd) => (
            <select id={id} aria-describedby={dd} value={privs} onChange={(e) => setPrivs(e.target.value)}>
              <option value="ro">{t("db.users.optRo")}</option>
              <option value="rw">{t("db.users.optRw")}</option>
              <option value="all">{t("db.users.optAll")}</option>
            </select>
          )}
        </Field>
        <div className="seg" role="group" aria-label={t("db.pw.source")}>
          <button type="button" className={`seg-btn ${!own ? "on" : ""}`} aria-pressed={!own} onClick={() => setOwn(false)}>
            {t("db.pw.random")}
          </button>
          <button type="button" className={`seg-btn ${own ? "on" : ""}`} aria-pressed={own} onClick={() => setOwn(true)}>
            {t("db.pw.own")}
          </button>
        </div>
        {own && (
          <Field label={t("db.pw.label")} hint={t("db.pw.rule2")} {...pwCheck(pw)} reply={said.at("pw")}>
            {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} type="password" autoComplete="new-password" placeholder={t("db.pw.ph")} maxLength={100} value={pw} onChange={(e) => setPw(e.target.value)} required />}
          </Field>
        )}
        {said.rest && <Alert>{said.rest}</Alert>}
        <FormEnd>
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send busy={busy}>{busy ? t("db.creating") : t("db.users.create")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}

function PrivDialog({ user, onClose, onSubmit }: { user: DbUser; onClose: () => void; onSubmit: (p: string) => Promise<void> }) {
  const t = useT();
  const [p, setP] = useState(user.privs);
  const [busy, setBusy] = useState(false);
  const said = useReply();
  return (
    <Modal title={t("db.users.privTitle", { user: user.user })} onClose={onClose}>
      <Form
        className="stack"
        onSubmit={async () => {
          setBusy(true);
          said.clear();
          try {
            await onSubmit(p);
          } catch (x) {
            said.fail(x);
            setBusy(false);
          }
        }}
      >
        <Field label={t("db.users.priv")}>
          {(id) => (
            <select id={id} value={p} onChange={(e) => setP(e.target.value)}>
              <option value="ro">{t("db.priv.ro")}</option>
              <option value="rw">{t("db.priv.rw")}</option>
              <option value="all">{t("db.priv.all")}</option>
            </select>
          )}
        </Field>
        {said.rest && <Alert>{said.rest}</Alert>}
        <FormEnd why={p === user.privs && t("form.clean")} ready={t("form.unsaved")}>
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send busy={busy}>{busy ? t("db.saving") : t("common.save")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}

// ---------- root passwords ----------
export function RootPasswords() {
  const t = useT();
  const [eng, setEng] = useState<string | null>(null);
  const [secret, setSecret] = useState<Secret>(null);
  const [note, setNote] = useState("");
  useExpire(note, () => setNote(""), OK_MS);
  const svcs = useServices().data?.services;
  const shown = ENGINES.filter((e) => engineOff(svcs, e) !== "not_installed"); // without a server there is no password to change
  if (shown.length === 0) return null;
  return (
    <Card title={t("db.root.title")}>
      <div className="stack">
        <p className="small muted">
          {t("db.root.intro", { file: "db.env" })}
        </p>
        {note && <Alert tone="ok">{note}</Alert>}
        <ul className="list">
          {shown.map((e) => (
            <li key={e} className="list-row">
              <div>
                <p>{ENGINE_LABEL[e]}</p>
                <p className="small muted">{e === "pgsql" ? t("db.root.devAcct") : t("db.root.rootAcct", { port: e === "mariadb" ? 3306 : 3307 })}</p>
              </div>
              <button className="btn btn-danger-ghost" onClick={() => setEng(e)}>
                {t("db.pw.change")}<span className="sr"> {ENGINE_LABEL[e]}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      {eng && (
        <PasswordDialog
          title={t("db.root.pwTitle", { engine: ENGINE_LABEL[eng] })}
          word={eng}
          hint={t("db.root.pwHint")}
          onClose={() => setEng(null)}
          onSubmit={async (p) => {
            const r = await post<{ password?: string }>(`/api/dbroot/${eng}/passwd`, { confirm: eng, ...(p ? { password: p } : {}) });
            const label = ENGINE_LABEL[eng];
            setEng(null);
            if (r.password) setSecret({ title: t("db.root.changedTitle", { engine: label }), label: t("db.pw.new"), value: r.password, note: t("db.root.alsoSaved") });
            else setNote(t("db.root.changedNote", { engine: label }));
          }}
        />
      )}
      {secret && <SecretDialog {...secret} onClose={() => setSecret(null)} />}
    </Card>
  );
}
