import type { ReactNode } from "react";
import { useT } from "../../i18n";
import { getRole } from "../../role";
import { Alert, Field } from "../../ui";
import { limitText, toSlowList, type CfgKey } from "./slow";

/** Below this many seconds nearly every query is written down. The server refuses it as a new value, but it can still be there from before. */
const LEAST = 0.1;

/** The log file of MySQL. This switch is its only place: the list on the Slow queries card does not need the file. Nothing changes until the form is saved. */
export function SlowLogSwitch({ log, limit, on, value, onSwitch, onLimit }: { log: CfgKey; limit: CfgKey; on: boolean; value: string; onSwitch: (on: boolean) => void; onLimit: (v: string) => void }) {
  const t = useT();
  const all = log.live === "1" && limit.live !== "" && Number(limit.live) < LEAST;
  return (
    <div className="stack">
      <div className="set-row">
        <div>
          <h3 className="h3"><span id="slowlog-t">{t("db.cfg.log.t")}</span> <span className="mono small muted">{log.key}</span></h3>
          <p id="slowlog-d" className="small muted wrap-any">{t("db.cfg.log.d", { file: log.file ?? "" })}</p>
        </div>
        <button type="button" role="switch" aria-checked={on} aria-labelledby="slowlog-t" aria-describedby="slowlog-d" className={`switch ${on ? "on" : ""}`} onClick={() => onSwitch(!on)}>
          <span className="switch-knob" />
        </button>
      </div>
      {on && (
        <>
          <Alert tone="warn">{t("db.cfg.log.warn")}{all && ` ${t("db.cfg.log.all")}`}</Alert>
          <div className="slow-limit">
            <Field label={<>{t("db.cfg.log.limit")} <span className="mono small muted">{limit.key}</span></>} hint={limitText(limit.live, t("db.cfg.log.range"))}>
              {(id, dd) => <input id={id} aria-describedby={dd} className="mono" inputMode="decimal" value={value} placeholder={t("db.cfg.unchanged")} onChange={(e) => onLimit(e.target.value)} />}
            </Field>
          </div>
        </>
      )}
    </div>
  );
}

/** MariaDB: its recording is turned on and off on the Slow queries card, so here is only how it stands. */
export function SlowLogState({ log }: { log: CfgKey }): ReactNode {
  const t = useT();
  return (
    <p className="small">
      {t((log.live || log.value) === "1" ? "db.cfg.rec.on" : "db.cfg.rec.off")}{" "}
      {getRole() === "admin" && <button data-read type="button" className="linklike" onClick={toSlowList}>{t("db.cfg.rec.open")}</button>}
    </p>
  );
}
