import { RotateCw } from "lucide-react";
import { fmtTime } from "../../api";
import { useT } from "../../i18n";
import { fmtAgo } from "../../lib";
import { Card, Chip } from "../../ui";
import { backupHealth, INTERNAL, locLabel, SECRETS, type HealthRow } from "./model";

export interface BackupCfg {
  time: string;
  keep: number;
  days: number;
  extra_days: number;
  enabled: boolean;
  every_days: number;
}

const TONE = { ok: "ok", same: "warn", late: "warn", part: "warn", off: "warn", none: "bad" } as const;
const ENGINE: Record<string, string> = { pgsql: "PostgreSQL", mysql: "MySQL", mariadb: "MariaDB" };

/**
 * Jawaban pertama halaman Backup: kapan backup utuh terakhir, di disk mana, apakah disknya terpasang, dan apakah jadwalnya masih jalan.
 * `copied`: ada salinan terbaru di disk lain, jadi backup di disk internal bukan satu-satunya.
 */
export default function BackupStatus({ rows, cfg, copied, onRecheck }: { rows: HealthRow[]; cfg: BackupCfg | null; copied: boolean; onRecheck: () => void }) {
  const t = useT();
  const { last, readable, late } = backupHealth(rows, cfg);
  const skipped = last?.skipped ?? [];
  const state = !last ? "none" : !last.available ? "off" : late ? "late" : skipped.length ? "part" : last.loc === INTERNAL && !copied ? "same" : "ok";
  const place = (r: HealthRow) => locLabel(r.loc, t("ops.bkl.internalIn"));
  // Keadaan "same" sudah dijelaskan peringatan di atas kartu ini, beserta langkahnya; "part" punya barisnya sendiri di bawah.
  const say = { ok: "", same: "", part: "", none: t("ops.bks.none"), late: t("ops.bks.lateNote"), off: readable ? t("ops.bks.readable", { at: fmtTime(readable.at), loc: place(readable) }) : t("ops.bks.noneReadable") }[state];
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
                <dd><strong>{skipped.map((e) => ENGINE[e] ?? e).join(", ")}</strong>. {t("ops.bks.missingWhy")} <a href="#/aplikasi">{t("ops.bks.missingGo")}</a></dd>
              </div>
            )}
            <div>
              <dt>{t("ops.bks.secrets")}</dt>
              <dd>
                {last.files.includes(SECRETS) ? t("ops.bks.secretsOn") : <>{t("ops.bks.secretsOff")} <a href="#/dokumen/05-backup">{t("ops.bks.secretsHow")}</a></>}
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
            <button type="button" className="btn" onClick={onRecheck}>
              <RotateCw size={18} aria-hidden="true" /> {t("ops.bks.recheck")}
            </button>
          )}
        </div>
      )}
    </Card>
  );
}
