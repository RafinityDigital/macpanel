import { fmtMem } from "../../lib";
import { useT } from "../../i18n";
import { Chip } from "../../ui";

export interface MemDetail {
  app: number | null;
  wired: number | null;
  compressed: number | null;
  cached: number | null;
  swap_used: number | null;
  swap_total: number | null;
  pressure: "" | "normal" | "warn" | "critical";
}

export type MemPart = { key: "app" | "wired" | "compressed" | "cached"; bytes: number; pct: number };

/** Only the parts that could be read, in the order of Activity Monitor. Percentages of the total RAM, capped so that the bar does not exceed 100%. */
export function memParts(d: MemDetail | null | undefined, total: number): MemPart[] {
  if (!d || !(total > 0)) return [];
  const out: MemPart[] = [];
  let room = 100;
  for (const key of ["app", "wired", "compressed", "cached"] as const) {
    const v = d[key];
    if (v == null || v < 0) continue;
    const pct = Math.min(room, (v / total) * 100);
    room -= pct;
    out.push({ key, bytes: v, pct });
  }
  return out;
}

const tone = { normal: "ok", warn: "warn", critical: "bad" } as const;

export default function MemBreakdown({ d, total }: { d: MemDetail | null | undefined; total: number }) {
  const t = useT();
  const parts = memParts(d, total);
  if (!d || parts.length === 0) return null;
  const swapKnown = d.swap_used != null && d.swap_total != null;
  return (
    <div className="mem-detail">
      <div className="mem-bar" role="img" aria-label={parts.map((p) => `${t(`ov.mem.part.${p.key}`)} ${fmtMem(p.bytes)}`).join(", ")}>
        {parts.map((p) => (
          <span key={p.key} className={`mem-seg mem-${p.key}`} style={{ width: `${p.pct}%` }} />
        ))}
      </div>
      <dl className="mem-legend">
        {parts.map((p) => (
          <div key={p.key}>
            <dt>
              <span className={`mem-dot mem-${p.key}`} aria-hidden="true" />
              {t(`ov.mem.part.${p.key}`)}
            </dt>
            <dd>{fmtMem(p.bytes)}</dd>
          </div>
        ))}
        {swapKnown && (
          <div>
            <dt>{t("ov.mem.swap")}</dt>
            <dd>{d.swap_total === 0 ? t("ov.mem.swapNone") : t("ov.mem.swapOf", { used: fmtMem(d.swap_used), total: fmtMem(d.swap_total) })}</dd>
          </div>
        )}
        {d.pressure && (
          <div>
            <dt>{t("ov.mem.pressure")}</dt>
            <dd>
              <Chip tone={tone[d.pressure]}>{t(`ov.mem.press.${d.pressure}`)}</Chip>
            </dd>
          </div>
        )}
      </dl>
    </div>
  );
}
