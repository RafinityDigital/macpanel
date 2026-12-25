import { useT } from "../../i18n";
import { Field } from "../../ui";
import type { AddForm } from "./egressModel";

interface Props {
  form: AddForm;
  set: (k: keyof AddForm, v: string) => void;
  /** Editing a connection that already has a login: the fields are empty because the stored one is never sent back. */
  keepLogin?: boolean;
  noLogin?: boolean;
}

/** Address and login of a custom proxy; the same when adding and when editing. */
export default function UpstreamFields({ form, set, keepLogin, noLogin }: Props) {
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
      <Field label={t("egress.f.host")}>{(id) => <input id={id} placeholder="proxy.example.com" value={form.host} onChange={(ev) => set("host", ev.target.value.trim())} />}</Field>
      <Field label={t("egress.f.upPort")}>{(id) => <input id={id} inputMode="numeric" placeholder="3128" value={form.up_port} onChange={(ev) => set("up_port", ev.target.value)} />}</Field>
      <Field label={t("egress.f.loginUser")} hint={t(keepLogin ? "proxy.edit.loginHint" : "egress.f.loginHint")}>{(id, d) => <input id={id} aria-describedby={d} disabled={noLogin} placeholder={t(keepLogin ? "proxy.edit.keep" : "egress.f.loginUserPh")} value={form.user} onChange={(ev) => set("user", ev.target.value)} />}</Field>
      <Field label={t("egress.f.loginPw")}>{(id) => <input id={id} type="password" autoComplete="new-password" disabled={noLogin} placeholder={t(keepLogin ? "proxy.edit.keep" : "egress.f.loginPwPh")} value={form.password} onChange={(ev) => set("password", ev.target.value)} />}</Field>
    </>
  );
}
