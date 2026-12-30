import { useState } from "react";
import { useT } from "../../i18n";
import { Alert, Modal } from "../../ui";
import { Fold } from "../ui/Fold";
import { AuthUserList } from "./AuthUsers";

/** `users`: how many can sign in. `site`: the site itself already asks for a password, at every address. */
export interface PublicAuthInfo { on: boolean; users: number; site: boolean }

/** Asks visitors from the internet for a password, and nobody else. Without a user nobody could get in, so the first one is made right here. */
export function PublicAuth({ name, auth, open, busy, onSet, onReload }: { name: string; auth: PublicAuthInfo; /** the site is reachable now */ open: boolean; busy: boolean; onSet: (on: boolean) => void; onReload: () => void }) {
  const t = useT();
  const empty = auth.users === 0;
  const [wanted, setWanted] = useState(false); // turned on before there was a user
  const [shown, setShown] = useState(auth.on && empty);
  const [ask, setAsk] = useState(false);
  if (auth.site) {
    return (
      <div className="set-row part">
        <div>
          <h3 className="h3">{t("guard.pa.title")}</h3>
          <p className="small muted">{t("guard.pa.site")} <a href={`#/website/${name}/akses`}>{t("guard.chk.openAccess")}</a></p>
        </div>
      </div>
    );
  }
  const flip = () => {
    if (auth.on) return open ? setAsk(true) : onSet(false);
    if (!empty) return onSet(true);
    setWanted(!wanted);
    setShown(!wanted);
  };
  const changed = (added: boolean) => {
    if (!added || !wanted) return onReload();
    setWanted(false);
    onSet(true);
  };
  return (
    <div className="stack part">
      <div className="set-row">
        <div>
          <h3 id="pub-auth" className="h3">{t("guard.pa.title")}</h3>
          <p id="pub-auth-d" className="small muted">{t(auth.on ? "guard.pa.on" : "guard.pa.off")} {t("guard.pa.calls")}</p>
        </div>
        <button type="button" role="switch" aria-checked={auth.on} aria-labelledby="pub-auth" aria-describedby="pub-auth-d" disabled={busy} className={`switch ${auth.on ? "on" : ""}`} onClick={flip}>
          <span className="switch-knob" />
        </button>
      </div>
      {auth.on && empty && <Alert tone="warn">{t("guard.pa.shut")}</Alert>}
      {(auth.on || wanted) && (
        <Fold title={t("guard.pa.users")} meta={empty ? undefined : t("guard.pa.count", { n: auth.users })} open={shown} onToggle={setShown}>
          <AuthUserList name={name} note={t(wanted ? "guard.pa.first" : "guard.pa.who")} onChanged={changed} />
        </Fold>
      )}
      {ask && (
        <Modal title={t("guard.pa.askT", { name })} onClose={() => setAsk(false)}>
          <div className="stack">
            <p>{t("guard.pa.askD")}</p>
            <div className="row-end">
              <button data-read type="button" className="btn" data-autofocus onClick={() => setAsk(false)}>{t("common.cancel")}</button>
              <button type="button" className="btn btn-danger" onClick={() => { setAsk(false); onSet(false); }}>{t("guard.pa.go")}</button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
