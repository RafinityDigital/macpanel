import { num } from "./model";
import { useT } from "../../i18n";

export interface PowerNow {
  chip: number | null;
  dc_in: number | null;
  system: number | null;
  cpu?: number | null;
  gpu?: number | null;
  ane?: number | null;
  ram?: number | null;
}

export type PowerKey = "cpu" | "gpu" | "ane" | "ram" | "other";
export type PowerPart = { key: PowerKey; w: number; pct: number };

const PARTS = ["cpu", "gpu", "ane", "ram"] as const;

/**
 * Rincian daya sistem. CPU, GPU, Neural Engine, dan RAM diukur macmon; "other" = sisa daya sistem yang tidak punya
 * sensor sendiri (SSD, disk USB, Wi-Fi, kipas, catu daya). Persen dari daya sistem. Tanpa daya sistem: kosong,
 * karena sisa dan persen tidak bisa dihitung jujur.
 */
export function powerParts(p: PowerNow | null | undefined): PowerPart[] {
  const sys = p?.system;
  if (!p || sys == null || !(sys > 0)) return [];
  const known = PARTS.filter((k) => p[k] != null && (p[k] as number) >= 0).map(
    (k) => ({ key: k as PowerKey, w: p[k] as number }),
  );
  if (known.length === 0) return [];
  const sum = known.reduce((a, x) => a + x.w, 0);
  const parts = [
    ...known,
    { key: "other" as PowerKey, w: Math.max(0, sys - sum) },
  ];
  let room = 100;
  return parts.map((x) => {
    const pct = Math.min(room, (x.w / sys) * 100);
    room -= pct;
    return { ...x, pct };
  });
}

const fmtW = (w: number) => `${num(w, w < 10 ? 2 : 1)} W`;

export default function PowerBreakdown({
  p,
  compact = false,
}: {
  p: PowerNow | null | undefined;
  compact?: boolean;
}) {
  const t = useT();
  const parts = powerParts(p);
  if (parts.length === 0) return null;
  const shown = compact
    ? parts.filter((x) => x.key !== "ane" || x.w > 0)
    : parts;
  return (
    <div className="mem-detail pow-detail">
      <div
        className="mem-bar"
        role="img"
        aria-label={t("system.hw.pow.aria", {
          list: shown
            .map((x) => `${t(`system.hw.pow.part.${x.key}`)} ${fmtW(x.w)}`)
            .join(", "),
        })}
      >
        {parts.map((x) => (
          <span
            key={x.key}
            className={`mem-seg pow-${x.key}`}
            style={{ width: `${x.pct}%` }}
          />
        ))}
      </div>
      <dl className="mem-legend">
        {shown.map((x) => (
          <div key={x.key}>
            <dt>
              <span className={`mem-dot pow-${x.key}`} aria-hidden="true" />
              {t(`system.hw.pow.part.${x.key}`)}
            </dt>
            <dd>{fmtW(x.w)}</dd>
          </div>
        ))}
      </dl>
      {!compact && (
        <p className="small muted">{t("system.hw.pow.otherHint")}</p>
      )}
    </div>
  );
}
