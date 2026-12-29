import { RotateCw } from "lucide-react";
import { fmtTime } from "../../api";
import { useT } from "../../i18n";
import { fmtAgo } from "../../lib";
import { Card, Chip } from "../../ui";
import { skippedName, startPages } from "./engines";
import { backupHealth, INTERNAL, isForUpdate, locLabel, SECRETS, SECRETS_URL, type HealthRow, type SecretsMode } from "./model";

export interface BackupCfg {
  time: string;
  keep: number;
  days: number;
  extra_days: number;
  enabled: boolean;
  every_days: number;
}

const TONE = { ok: "ok", same: "warn", late: "warn", part: "warn", off: "warn", none: "bad" } as const;
/** Why the latest backup has no secrets. The key may have been set after that backup was made, so "not set" is not always true. */
const NO_SECRETS = { off: "ops.bks.secretsOff", noage: "ops.bks.secretsNoAge", broken: "ops.bks.secretsBroken", on: "ops.bks.secretsLater" } as const;

/**
 * The first answer of the Backup page: when the last complete backup was made, on which disk, whether it is mounted, and whether the schedule still runs.
 * `copied`: there is a recent copy on another disk, so a backup on the internal disk is not the only one.
 * `secrets`: the state of the secrets key now; null = not read yet, or it could not be read.
 */
export default function BackupStatus({ rows, cfg, copied, secrets, onRecheck }: { rows: HealthRow[]; cfg: BackupCfg | null; copied: boolean; secrets: SecretsMode | null; onRecheck: () => void }) {
  const t = useT();
  const { last, readable, late } = backupHealth(rows, cfg);
  const skipped = last?.skipped ?? [];
  const start = startPages(skipped);
  const state = !last ? "none" : !last.available ? "off" : late ? "late" : skipped.length ? "part" : last.loc === INTERNAL && !copied ? "same" : "ok";
  const place = (r: HealthRow) => locLabel(r.loc, t("ops.bkl.internalIn"));
  // The state "same" is already explained by the warning above this card, with what to do; "part" has its own row below.
  const say = { ok: "", same: "", part: "", none: t("ops.bks.none"), late: t(last && isForUpdate(last) ? "ops.bks.lateUpdate" : "ops.bks.lateNote"), off: readable ? t("ops.bks.readable", { at: fmtTime(readable.at), loc: place(readable) }) : t("ops.bks.noneReadable") }[state];
  return (
    <Card title={t("ops.bks.title")} action={<Chip tone={TONE[state]}>{t(`ops.bks.st.${state}`)}</Chip>}>
      <dl className="kv pub-kv">
        {last && (
          <>
            <div>
              <dt>{t("ops.bks.when")}</dt>
              <dd><strong>{fmtTime(last.at)}</strong> <span className="muted">({fmtAgo(Date.now() / 1000 - last.at)})</span></dd>
            </div>
            <div>
              <dt>{t("ops.bks.where")}</dt>
              <dd>
                <strong>{locLabel(last.loc, t("ops.bkl.internal"))}</strong>
                {last.loc === INTERNAL && `, ${t("ops.bks.sameDisk")}`}
              </dd>
            </div>
            {skipped.length > 0 && (
              <div>
                <dt>{t("ops.bks.missing")}</dt>
                <dd>
                  <strong>{skipped.map(skippedName).join(", ")}</strong>. {t("ops.bks.missingWhy")}
                  {start.apps && <> <a href="#/aplikasi">{t("ops.bks.missingGo")}</a></>}
                  {start.docker && <> <a href="#/docker">{t("ops.bks.missingDocker")}</a></>}
                </dd>
              </div>
            )}
            <div>
              <dt>{t("ops.bks.secrets")}</dt>
              <dd>
                {last.files.includes(SECRETS) ? t("ops.bks.secretsOn") : (
                  <>
                    {t(secrets ? NO_SECRETS[secrets] : "ops.bks.secretsNot")}{" "}
                    {/* The address may already be this one (link pressed twice); the browser then does not move, so scroll here too. */}
                    {secrets !== "on" && <a href={SECRETS_URL}>{t(secrets === "off" ? "ops.bks.secretsHow" : "ops.bks.secretsGo")}</a>}
                  </>
                )}
              </dd>
            </div>
          </>
        )}
        {cfg && (
          <div>
            <dt>{t("ops.bks.sched")}</dt>
            <dd>{!cfg.enabled ? t("ops.bks.schedOff") : cfg.every_days === 1 ? t("ops.bks.daily", { time: cfg.time }) : t("ops.bks.everyN", { n: cfg.every_days, time: cfg.time })}</dd>
          </div>
        )}
      </dl>
      {say && (
        <div className="bks-note">
          <p className="small">{say}</p>
          {state === "off" && (
            <button data-read type="button" className="btn" onClick={onRecheck}>
              <RotateCw size={18} aria-hidden="true" /> {t("ops.bks.recheck")}
            </button>
          )}
        </div>
      )}
    </Card>
  );
}
