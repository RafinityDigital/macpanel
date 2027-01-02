import { useState } from "react";
import { Trash2, UserRound } from "lucide-react";
import { get, post } from "../../api";
import { Alert, Card, ConfirmDialog, Field, Form, FormEnd, Send, State, unless, useLoad, useReply } from "../../ui";
import { useT } from "../../i18n";
import { OK_MS, useExpire } from "../ui/useExpire";

export function AuthUsers({ name, enabled }: { name: string; enabled: boolean }) {
  const t = useT();
  return <Card title={t("dev.auth.title")}><AuthUserList name={name} note={t(enabled ? "dev.auth.on" : "dev.auth.off")} /></Card>;
}

/** The same users wherever they are asked for: on the Access tab, and below the password switch of the public address. */
export function AuthUserList({ name, note, onChanged }: { name: string; note: string; onChanged?: (added: boolean) => void }) {
  const t = useT();
  const q = useLoad(() => get<{ users: string[] }>(`/api/sites/${name}/auth`), [name]);
  const [user, setUser] = useState("");
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const said = useReply<"user" | "pw">({ user: ["err.sites.user_name_letters_digits", "err.sites.invalid_user_name"], pw: ["err.sites.password_8128_characters_without"] });
  useExpire(said.rest, said.clear);
  const [ok, setOk] = useState("");
  useExpire(ok, () => setOk(""), OK_MS);
  const [rm, setRm] = useState<string | null>(null);
  const add = async () => {
    setBusy(true);
    said.clear();
    setOk("");
    try {
      await post(`/api/sites/${name}/auth/users`, { user, password: pw });
      setOk(t("manage.auth.saved", { user }));
      setUser("");
      setPw("");
      q.reload();
      onChanged?.(true);
    } catch (x) {
      said.fail(x);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <p className="small muted">{note} {t("dev.auth.note")}</p>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} empty={!!q.data && q.data.users.length === 0} emptyState={{ kind: "start", compact: true, icon: UserRound, title: t("dev.auth.none"), desc: t("empty.auth.d") }} onRetry={q.reload}>
        <ul className="list">
          {q.data?.users.map((u) => (
            <li key={u} className="list-row">
              <span className="mono">{u}</span>
              <button className="btn btn-danger-ghost" onClick={() => setRm(u)}>
                <Trash2 size={18} aria-hidden="true" />
                {t("apps.remove")}<span className="sr"> {u}</span>
              </button>
            </li>
          ))}
        </ul>
      </State>
      <Form onSubmit={add} className="stack">
        <div className="grid2">
          <Field label={t("login.user")} need={!user} err={unless(user, /^[A-Za-z0-9._-]{1,32}$/, t("dev.auth.userRule"))} reply={said.at("user")}>{(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" placeholder={t("login.user.ph")} maxLength={32} value={user} onChange={(e) => setUser(e.target.value)} autoComplete="off" required />}</Field>
          <Field label={t("login.pw")} hint={t("dev.auth.pwHint")} need={!pw} err={unless(pw, pw.length >= 8, t("dev.auth.pwShort"))} late reply={said.at("pw")}>{(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} type="password" placeholder={t("dev.auth.pwHint")} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" maxLength={128} required />}</Field>
        </div>
        {said.rest && <Alert>{said.rest}</Alert>}
        {ok && <Alert tone="ok">{ok}</Alert>}
        <FormEnd>
          <Send tone="plain" busy={busy}>{busy ? t("dev.php.saving") : t("dev.auth.addOrReplace")}</Send>
        </FormEnd>
      </Form>
      {rm && (
        <ConfirmDialog
          title={t("dev.auth.rmTitle", { name: rm })}
          word={rm}
          verb={t("dev.auth.rmVerb")}
          body={<p>{t("dev.auth.rmBody")}</p>}
          onConfirm={async () => {
            await post(`/api/sites/${name}/auth/users/${rm}/remove`, {});
            said.clear();
            setOk(t("manage.auth.removed", { user: rm }));
            q.reload();
            onChanged?.(false);
          }}
          onClose={() => setRm(null)}
        />
      )}
    </>
  );
}
