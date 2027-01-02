import { useT } from "../../i18n";
import { Field, inRange, unless } from "../../ui";
import { CRED_RE, HOST_RE, type AddForm } from "./egressModel";

interface Props {
  form: AddForm;
  set: (k: keyof AddForm, v: string) => void;
  /** Editing a connection that already has a login: the fields are empty because the stored one is never sent back. */
  keepLogin?: boolean;
  noLogin?: boolean;
  /** The address changed, so the stored login does not hold any more. */
  again?: boolean;
  /** What the server said about one of these fields. */
  said: (field: "host" | "user") => string;
}

/** Which refusals belong to these fields. */
export const UPSTREAM_SAID = { host: ["err.vps.invalid_host"], user: ["err.vps.login_again", "err.warp.invalid_proxy_login_no", "err.warp.password_was_given_without"] };

/** Address and login of a custom proxy; the same when adding and when editing. */
export default function UpstreamFields({ form, set, keepLogin, noLogin = false, again = false, said }: Props) {
  const t = useT();
  return (
    <>
      <Field label={t("egress.f.scheme")}>
        {(id) => (
          <select id={id} value={form.scheme} onChange={(ev) => set("scheme", ev.target.value)}>
            <option value="http">HTTP</option>
            <option value="https">HTTPS</option>
            <option value="socks5">SOCKS5</option>
          </select>
        )}
      </Field>
      <Field label={t("egress.f.host")} need={!form.host} err={unless(form.host, HOST_RE, t("egress.p.host"))} late reply={said("host")}>
        {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} required placeholder="proxy.example.com" value={form.host} onChange={(ev) => set("host", ev.target.value.trim())} />}
      </Field>
      <Field label={t("egress.f.upPort")} need={!form.up_port} err={inRange(form.up_port, 1, 65535)}>
        {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} required inputMode="numeric" placeholder="3128" value={form.up_port} onChange={(ev) => set("up_port", ev.target.value)} />}
      </Field>
      <Field label={t("egress.f.loginUser")} hint={t(again ? "proxy.edit.again" : keepLogin ? "proxy.edit.loginHint" : "egress.f.loginHint")} need={!noLogin && !form.user && (again || !!form.password)} err={noLogin ? "" : unless(form.user, CRED_RE, t("egress.p.login"))} reply={said("user")}>
        {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} disabled={noLogin} placeholder={t(keepLogin ? "proxy.edit.keep" : "egress.f.loginUserPh")} value={form.user} onChange={(ev) => set("user", ev.target.value)} />}
      </Field>
      <Field label={t("egress.f.loginPw")} need={!noLogin && !form.password && (again || !!form.user)} err={noLogin ? "" : unless(form.password, CRED_RE, t("egress.p.login"))}>
        {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} type="password" autoComplete="new-password" disabled={noLogin} placeholder={t(keepLogin ? "proxy.edit.keep" : "egress.f.loginPwPh")} value={form.password} onChange={(ev) => set("password", ev.target.value)} />}
      </Field>
    </>
  );
}
