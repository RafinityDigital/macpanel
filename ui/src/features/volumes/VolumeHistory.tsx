import { HardDrive, Usb } from "lucide-react";
import { fmtTime } from "../../api";
import { Sparkline } from "../../charts";
import { decimalSep, useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { Card, Chip } from "../../ui";
import {
  fullness,
  smartKey,
  usageDelta,
  usedPct,
  type VolHistory,
  type Volume,
} from "./model";

/** Extra disks in Monitor: current usage, history within the selected range, SMART status, and disks that were disconnected.
 *  `vols` undefined = an old server without history: show just the mounted disks (without charts) instead of nothing. */
export default function VolumeHistory({
  vols,
  volumes,
  label,
}: {
  vols: VolHistory[] | undefined;
  volumes: Volume[] | null | undefined;
  label: string;
}) {
  const t = useT();
  const live = new Map((volumes ?? []).map((v) => [v.mount, v]));
  const rows: VolHistory[] =
    vols ??
    (volumes ?? [])
      .filter((v) => v.kind !== "internal")
      .map((v) => ({
        mount: v.mount,
        name: v.name,
        kind: v.kind,
        points: [],
        last_t: 0,
        total: v.total,
        used: v.used,
        mounted: true,
      }));
  if (rows.length === 0) return null;
  const num = (v: number) => String(Math.abs(v)).replace(".", decimalSep());
  return (
    <Card
      title={
        <>
          <HardDrive size={18} className="icon" aria-hidden="true" />{" "}
          {t("vol.hist.card")}
        </>
      }
    >
      <p className="small muted">{t("vol.hist.title", { label })}</p>
      <ul className="vol-list vol-rows extra-vols">
        {rows.map((v) => {
          const pct = usedPct(v);
          const tone = fullness(pct);
          const Icon = v.kind === "external" ? Usb : HardDrive;
          const delta = usageDelta(v.points);
          const sk = smartKey(live.get(v.mount)?.smart);
          return (
            <li key={v.mount} className="vol vol-row">
              <div className="vol-info">
                <div className="row vol-head">
                  <Icon size={16} className="icon" aria-hidden="true" />
                  <strong>{v.name}</strong>
                  {v.mounted ? (
                    tone !== "ok" && (
                      <Chip tone={tone}>
                        {tone === "bad" ? t("vol.full") : t("vol.nearFull")}
                      </Chip>
                    )
                  ) : (
                    <Chip tone="mute">{t("vol.hist.unplugged")}</Chip>
                  )}
                </div>
                <div
                  className="vol-meter"
                  role="img"
                  aria-label={t("vol.aria", {
                    name: v.name,
                    pct,
                    free: fmtBytes(v.total - v.used),
                  })}
                >
                  <span
                    className={`vol-fill vol-${v.mounted ? tone : "off"}`}
                    style={{ width: `${Math.max(pct, 1)}%` }}
                  />
                </div>
                <p className="small muted">
                  {t("vol.mini", {
                    pct,
                    free: fmtBytes(v.total - v.used),
                    total: fmtBytes(v.total),
                  })}
                </p>
                <p className="small muted">
                  {!v.mounted &&
                    v.last_t > 0 &&
                    `${t("vol.hist.lastSeen", { time: fmtTime(v.last_t) })} `}
                  {delta === null
                    ? t("vol.hist.noTrend")
                    : delta === 0
                      ? t("vol.hist.flat")
                      : t(delta > 0 ? "vol.hist.up" : "vol.hist.down", {
                          n: num(delta),
                        })}
                  {v.mounted && ` ${t(sk)}`}
                </p>
              </div>
              <div className="vol-spark">
                <Sparkline
                  pts={v.points}
                  label={t("vol.hist.spark", { name: v.name })}
                />
              </div>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
