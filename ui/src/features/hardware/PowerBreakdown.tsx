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
 * Breakdown of the system power. CPU, GPU, Neural Engine and RAM are measured by macmon; "other" = the rest of the system power, which has no sensor of its
 * own (other parts of the chip, SSD, USB disks, Wi-Fi, fan, power supply). Percentages of the system power. Without system power: empty, because the rest and
 * the percentages cannot be calculated honestly.
 */
export function powerParts(p: PowerNow | null | undefined): PowerPart[] {
  const sys = p?.system;
  if (!p || sys == null || !(sys > 0)) return [];
  const known = PARTS.filter((k) => p[k] != null && (p[k] as number) >= 0).map((k) => ({ key: k as PowerKey, w: p[k] as number }));
  if (known.length === 0) return [];
  const sum = known.reduce((a, x) => a + x.w, 0);
  const parts = [...known, { key: "other" as PowerKey, w: Math.max(0, sys - sum) }];
  let room = 100;
  return parts.map((x) => {
    const pct = Math.min(room, (x.w / sys) * 100);
    room -= pct;
    return { ...x, pct };
  });
}

export const fmtW = (w: number) => `${num(w, w < 10 ? 2 : 1)} W`;
export const fmtPct = (p: number) => (p > 0 && p < 1 ? "<1%" : `${num(p, 0)}%`);

/** Parts worth showing: the Neural Engine is hidden at 0 W (it is idle almost all the time). */
export const visibleParts = (parts: PowerPart[]) => parts.filter((x) => x.key !== "ane" || x.w > 0);

function Bar({ parts, label }: { parts: PowerPart[]; label: string }) {
  return (
    <div className="mem-bar pow-bar" role="img" aria-label={label}>
      {parts.map((x) => (
        <span key={x.key} className={`mem-seg pow-${x.key}`} style={{ width: `${x.pct}%` }} />
      ))}
    </div>
  );
}

function useAria(parts: PowerPart[]) {
  const t = useT();
  return t("system.hw.pow.aria", { list: visibleParts(parts).map((x) => `${t(`system.hw.pow.part.${x.key}`)} ${fmtW(x.w)}`).join(", ") });
}

/** Header of the Power card in Monitor: a large total, one block per component (watts and percent), then the bar. */
export function PowerStats({ p }: { p: PowerNow | null | undefined }) {
  const t = useT();
  const parts = powerParts(p);
  const aria = useAria(parts);
  if (parts.length === 0 || p?.system == null) return null;
  return (
    <div className="pow-head">
      <div className="pow-top">
        <div className="pow-total">
          <span className="pow-total-v">{fmtW(p.system)}</span>
          <span className="small muted">{t("system.hw.pow.totalLabel")}</span>
        </div>
        <ul className="pow-stats">
          {visibleParts(parts).map((x) => (
            <li key={x.key} className="pow-stat">
              <span className="pow-stat-l">
                <span className={`mem-dot pow-${x.key}`} aria-hidden="true" />
                {t(`system.hw.pow.part.${x.key}`)}
              </span>
              <span className="pow-stat-v">{fmtW(x.w)}</span>
              <span className="pow-stat-p">{fmtPct(x.pct)}</span>
            </li>
          ))}
        </ul>
      </div>
      <Bar parts={parts} label={aria} />
      <p className="small muted">{t("system.hw.pow.otherHint")}</p>
    </div>
  );
}

/** Compact version for one Machine health tile: a thin bar and a two-column list. */
export function PowerMini({ p }: { p: PowerNow | null | undefined }) {
  const t = useT();
  const parts = powerParts(p);
  const aria = useAria(parts);
  if (parts.length === 0) return null;
  return (
    <div className="pow-mini">
      <Bar parts={parts} label={aria} />
      <dl className="pow-mini-list">
        {visibleParts(parts).map((x) => (
          <div key={x.key}>
            <dt>
              <span className={`mem-dot pow-${x.key}`} aria-hidden="true" />
              {t(`system.hw.pow.part.${x.key}`)}
            </dt>
            <dd>{fmtW(x.w)}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
