import { useState } from "react";
import { ArrowRightLeft, FlaskConical, Info, ShieldCheck } from "lucide-react";
import { errText, get, post } from "../../api";
import { trackJob } from "../../jobs";
import { Alert, Chip, ConfirmDialog, EmptyState, FormEnd, Modal, Send, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { confirmWord, defaultPick, hasInstalledNewer, rowState, selectable, type DbEngine, type Mode, type VersionsResp } from "./versionModel";

/** "Change version" in the style of aaPanel: a list of versions, pick one, then a guided flow (install, rehearse, switch) that runs as a job. */
export function VersionSwitch({ engine, onClose, onDone }: { engine: DbEngine; onClose: () => void; onDone: () => void }) {
  const t = useT();
  const { data, error, loading, reload } = useLoad(() => get<VersionsResp>(`/api/db/${engine}/versions`), [engine]);
  const [picked, setPicked] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode | null>(null);
  const rows = data?.versions ?? [];
  const pick = picked ?? defaultPick(rows);
  const chosen = rows.find((r) => r.version === pick);
  const word = chosen ? confirmWord(rows, chosen.version) : "";
  const title = data ? t("db.ver.title", { engine: data.label }) : t("db.ver.titleLoading");

  return (
    <Modal title={title} onClose={onClose} wide>
      <State loading={loading && !data} error={error} stale={!!data} onRetry={reload}>
        {data && (
          <div className="stack">
            <p className="muted">{t("db.ver.intro", { engine: data.label, active: data.active })}</p>
            {data.note && <Alert tone="warn">{data.note.startsWith("daftar Homebrew") ? t("manage.db.brewNote") : data.note}</Alert>}
            <div role="radiogroup" aria-label={t("db.ver.pickLabel")}>
              {rows.map((r) => {
                const st = rowState(r);
                const id = `ver-${engine}-${r.version}`;
                return (
                  <label key={r.version} htmlFor={id} className="list-row ver-row" style={{ cursor: selectable(r) ? "pointer" : "default", color: selectable(r) || st === "active" ? undefined : "var(--muted)" }}>
                    <span className="ver-pick">
                      <input id={id} type="radio" name={`ver-${engine}`} checked={pick === r.version} disabled={!selectable(r)} onChange={() => setPicked(r.version)} />
                      <span className="mono">
                        {data.label} {r.version}
                      </span>
                    </span>
                    {st === "active" && <Chip tone="ok">{t("db.ver.active")}</Chip>}
                    {st === "installed" && <Chip tone="info">{t("db.ver.installed")}</Chip>}
                    {st === "available" && <Chip tone="mute">{t("db.ver.available")}</Chip>}
                    {st === "older" && <Chip tone="mute">{t("db.ver.older")}</Chip>}
                  </label>
                );
              })}
            </div>
            {!defaultPick(rows) && <EmptyState kind="ok" compact title={t("db.ver.none")} />}
            {hasInstalledNewer(rows) && (
              <p className="small muted">
                <Info size={14} aria-hidden="true" /> {t("db.ver.installedHint")}
              </p>
            )}
            <Alert tone="warn">{t("db.ver.warn")}</Alert>
            <p className="small muted">
              <ShieldCheck size={14} aria-hidden="true" /> {t("db.ver.safety")}
            </p>
            <FormEnd className="form-end form-end-start" lacks={[!chosen && t("db.ver.lack")]}>
              <button className="btn" disabled={!chosen} onClick={() => setMode("rehearse")}>
                <FlaskConical size={18} aria-hidden="true" />
                {t("db.ver.btnRehearse")}
              </button>
              <Send onClick={() => setMode("switch")}>
                <ArrowRightLeft size={18} aria-hidden="true" />
                {t("db.ver.btnSwitch")}
              </Send>
            </FormEnd>
          </div>
        )}
      </State>
      {mode && chosen && (
        <ConfirmDialog
          title={t(mode === "rehearse" ? "db.ver.confirmRehearse" : "db.ver.confirmSwitch", { engine: data?.label ?? "", version: chosen.version })}
          word={word}
          verb={t(mode === "rehearse" ? "db.ver.doRehearse" : "db.ver.doSwitch")}
          body={<p>{t(mode === "rehearse" ? "db.ver.bodyRehearse" : "db.ver.bodySwitch", { engine: data?.label ?? "", from: data?.active ?? "", to: chosen.version })}</p>}
          onConfirm={async () => {
            try {
              const r = await post<{ job: number }>(`/api/db/${engine}/upgrade`, { version: chosen.version, mode, confirm: word });
              trackJob(r.job, t("db.ver.jobLabel", { engine: data?.label ?? "", version: chosen.version }), onDone);
              setMode(null);
              onClose();
            } catch (x) {
              throw new Error(errText(x));
            }
          }}
          onClose={() => setMode(null)}
        />
      )}
    </Modal>
  );
}
