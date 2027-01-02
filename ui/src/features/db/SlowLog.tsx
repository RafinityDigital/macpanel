import type { ReactNode } from "react";
import { Trash2 } from "lucide-react";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { getRole } from "../../role";
import { Alert, ConfirmDialog, Field } from "../../ui";
import { limitText, toSlowList, type CfgKey } from "./slow";

/** Below this many seconds nearly every query is written down. The server refuses it as a new value, but it can still be there from before. */
const LEAST = 0.1;

/** The log file of MySQL. This switch is its only place: the list on the Slow queries card does not need the file. Nothing changes until the form is saved. */
export function SlowLogSwitch({ log, limit, on, value, reply, busy, onSwitch, onLimit, onDelete }: { log: CfgKey; limit: CfgKey; on: boolean; value: string; /** what the server said about the limit */ reply: string; busy: boolean; onSwitch: (on: boolean) => void; onLimit: (v: string) => void; onDelete: () => void }) {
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
            <Field label={<>{t("db.cfg.log.limit")} <span className="mono small muted">{limit.key}</span></>} hint={limitText(limit.live, t("db.cfg.log.range"))} reply={reply}>
              {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" inputMode="decimal" value={value} placeholder={t("db.cfg.unchanged")} onChange={(e) => onLimit(e.target.value)} />}
            </Field>
          </div>
        </>
      )}
      {!!log.size && (
        <div className="set-row">
          <p className="small muted">{t("db.cfg.log.size", { size: fmtBytes(log.size) })}</p>
          <button type="button" className="btn btn-danger-ghost" disabled={busy} onClick={onDelete}>
            <Trash2 size={18} aria-hidden="true" /> {t("db.cfg.log.del")}
          </button>
        </div>
      )}
    </div>
  );
}

/** Not inside the form of the settings: the buttons of the dialog would save that form. */
export function DeleteSlowLog({ engine, log, onConfirm, onClose }: { engine: string; log: CfgKey; onConfirm: () => Promise<void>; onClose: () => void }) {
  const t = useT();
  return (
    <ConfirmDialog
      title={t("db.cfg.log.ask")}
      word={engine}
      verb={t("db.cfg.log.del")}
      body={(
        <div className="stack">
          <p className="wrap-any">{t("db.cfg.log.body", { file: log.file ?? "", size: fmtBytes(log.size) })}</p>
          {log.live === "1" && <p className="small muted">{t("db.cfg.log.stays")}</p>}
        </div>
      )}
      onConfirm={onConfirm}
      onClose={onClose}
    />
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
