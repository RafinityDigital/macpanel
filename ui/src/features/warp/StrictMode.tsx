import { useState } from "react";
import { post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Modal } from "../../ui";
import type { WarpStatus } from "./model";
import { isStrict, moving } from "./moving";
import { tunEngaged, type TunStatus } from "./tunModel";
import { useAct } from "./useAct";

/** Mode ketat: koneksi yang mati menahan lalu lintas yang tercakup, bukan membiarkannya keluar tanpa proxy. */
export default function StrictMode({ w, tun, reload }: { w: WarpStatus; tun: TunStatus | null; reload: () => Promise<unknown> }) {
  const t = useT();
  const { busy, note, act } = useAct(reload);
  const [ask, setAsk] = useState(false);
  const on = !!w.sysproxy.strict;
  const set = (enabled: boolean) => act("strict", () => moving(() => post("/api/warp/strict", { enabled }), isStrict(enabled, tunEngaged(tun))), t(enabled ? "proxy.strict.on" : "proxy.strict.off"));
  return (
    <section className="stack" aria-labelledby="px-strict">
      <div className="px-protect-head">
        <h3 className="h3" id="px-strict">{t("proxy.strict")}</h3>
        <button type="button" role="switch" aria-checked={on} aria-labelledby="px-strict" aria-describedby="px-strict-d" disabled={!!busy} className={`switch ${on ? "on" : ""}`} onClick={() => (on && (w.sysproxy.held || tun?.state === "held") ? setAsk(true) : void set(!on))}>
          <span className="switch-knob" />
        </button>
      </div>
      <p className="small" id="px-strict-d">{t("proxy.strict.short")}</p>
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      <p className="small muted">{t("proxy.strict.limits")}</p>
      <details className="px-more">
        <summary>{t("proxy.more")}</summary>
        <div className="stack">
          {["reboot", "change", "bypass", "net"].map((k) => <p key={k} className="small">{t(`proxy.strict.more.${k}`)}</p>)}
        </div>
      </details>
      {ask && (
        <Modal title={t("proxy.strict.askTitle")} onClose={() => setAsk(false)}>
          <div className="stack">
            <p>{t("proxy.strict.askBody")}</p>
            <div className="row-end">
              <button type="button" className="btn" data-autofocus onClick={() => setAsk(false)}>{t("common.cancel")}</button>
              <button type="button" className="btn btn-primary" onClick={() => { setAsk(false); void set(false); }}>{t("proxy.strict.askGo")}</button>
            </div>
          </div>
        </Modal>
      )}
    </section>
  );
}
