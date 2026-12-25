import { HardDrive, Usb } from "lucide-react";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { KIND_KEY, fullness, usedPct, type Volume } from "./model";

/** Disks other than the main internal disk (external, network, image) for Overview and Monitor; same source as the Mounted disks card. */
export default function ExtraVolumes({ volumes }: { volumes: Volume[] | null | undefined }) {
  const t = useT();
  const extra = (volumes ?? []).filter((v) => v.kind !== "internal");
  if (extra.length === 0) return null;
  return (
    <div className="stack extra-vols">
      <p className="small muted">{t("vol.extra")}</p>
      <ul className="stack vol-list">
        {extra.map((v) => {
          const pct = usedPct(v);
          const tone = fullness(pct);
          const Icon = v.kind === "external" ? Usb : HardDrive;
          return (
            <li key={v.mount} className="vol">
              <div className="row vol-head">
                <Icon size={16} className="icon" aria-hidden="true" />
                <strong>{v.name}</strong>
                <span className="small muted">{t(KIND_KEY[v.kind])}</span>
                {tone !== "ok" && <span className="small">{tone === "bad" ? t("vol.full") : t("vol.nearFull")}</span>}
              </div>
              <div className="vol-meter" role="img" aria-label={t("vol.aria", { name: v.name, pct, free: fmtBytes(v.free) })}>
                <span className={`vol-fill vol-${tone}`} style={{ width: `${Math.max(pct, 1)}%` }} />
              </div>
              <p className="small muted">{t("vol.mini", { pct, free: fmtBytes(v.free), total: fmtBytes(v.total) })}</p>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
