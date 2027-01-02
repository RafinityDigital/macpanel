import { useState } from "react";
import { useT } from "../../i18n";
import { Field, useReply } from "../../ui";
import { focusIn } from "./useStep";

/** The Mac password for one action through sudo. It leaves the state as soon as it is sent and is not stored anywhere in the browser. */
export function useSudo() {
  const [pw, setPw] = useState("");
  const said = useReply<"pw">({ pw: ["lab.domain.wrong_sudo_password"] });
  return {
    pw,
    setPw,
    reply: said.at("pw"),
    /** The password, to send it; from here on the field is empty. */
    take: () => {
      setPw("");
      said.clear();
      return pw;
    },
    /** True when the error is about the password: then the field says it. */
    told: (e: unknown) => said.fail(e),
  };
}

export function SudoField({ sudo, hint, label, busy, focus = false }: { sudo: ReturnType<typeof useSudo>; hint: string; label?: string; busy: boolean; /** the form opened because of a button: start here */ focus?: boolean }) {
  const t = useT();
  return (
    <Field label={label ?? t("fw.install.pw")} hint={hint} need={!sudo.pw} reply={sudo.reply}>
      {(id, dd, bad) => <input id={id} ref={focus ? focusIn : undefined} aria-describedby={dd} aria-invalid={bad} required type="password" autoComplete="new-password" placeholder={t("fw.install.pwPh")} value={sudo.pw} disabled={busy} onChange={(e) => sudo.setPw(e.target.value)} />}
    </Field>
  );
}
