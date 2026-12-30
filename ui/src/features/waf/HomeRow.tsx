import { RefreshCw } from "lucide-react";
import { useT, type Key } from "../../i18n";
import { serverNow } from "../../jobs";
import { fmtAgo } from "../../lib";
import type { Home } from "./guard";

const UNKNOWN: Record<string, Key> = { vpn: "guard.home.vpn", offline: "guard.home.offline" };

/** The connection of this home is left out of the automatic blocking, for as long as its address is known. */
export function HomeRow({ home, busy, onSet, onLook }: { home: Home; busy: boolean; onSet: (on: boolean) => void; onLook: () => void }) {
  const t = useT();
  const known = home.on && !!home.ip;
  const state = known ? t("guard.home.known", { ip: home.ip, ago: fmtAgo(serverNow() - home.at) }) : t(!home.on ? "guard.home.off" : (UNKNOWN[home.why] ?? "guard.home.never"));
  return (
    <div className="stack">
      <div className="set-row">
        <div>
          <h3 id="waf-home" className="h3">{t("guard.home.title")}</h3>
          <p id="waf-home-d" className="small muted wrap-any">{state}</p>
          {home.on && home.why !== "vpn" && <p className="small muted">{t("guard.home.how")}</p>}
          {known && <p className="small muted">{t("guard.home.note")}</p>}
        </div>
        <button type="button" role="switch" aria-checked={home.on} aria-labelledby="waf-home" aria-describedby="waf-home-d" disabled={busy} className={`switch ${home.on ? "on" : ""}`} onClick={() => onSet(!home.on)}>
          <span className="switch-knob" />
        </button>
      </div>
      {home.on && <div className="row"><button type="button" className="btn btn-sm" disabled={busy} onClick={onLook}><RefreshCw size={16} aria-hidden="true" /> {t("guard.home.look")}</button></div>}
    </div>
  );
}
