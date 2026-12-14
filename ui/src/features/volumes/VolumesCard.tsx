import { HardDrive, Usb } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { Card, Chip, State } from "../../ui";
import { KIND_KEY, fullness, usedPct, type Volume } from "./model";

export type VolumesLoad = { data: { volumes: Volume[] } | null; loading: boolean; error: string; reload: () => void };
export const loadVolumes = () => get<{ volumes: Volume[] }>("/api/sys/volumes");

/** Disk yang terpasang (internal dan eksternal), dibaca dari mount; hanya baca. `show` menyaring sesuai pilihan disk. */
export default function VolumesCard({ q, show, onOpen }: { q: VolumesLoad; show?: (v: Volume) => boolean; onOpen?: (v: Volume) => void }) {
  const t = useT();
  const vols = (q.data?.volumes ?? []).filter((v) => !show || show(v));
  return (
    <Card title={t("vol.title")} action={<button className="btn" onClick={q.reload}>{t("vol.refresh")}</button>}>
      <State loading={q.loading && !q.data} error={q.error} onRetry={q.reload}>
        {q.data && (
          <div className="stack">
            <p className="small muted">{t("vol.intro", { n: vols.length })}</p>
            <ul className={onOpen ? "vol-grid" : "stack vol-list"}>
              {vols.map((v) => {
                const pct = usedPct(v);
                const tone = fullness(pct);
                const Icon = v.kind === "external" ? Usb : HardDrive;
                return (
                  <li key={v.mount} className="vol">
                    <div className="row vol-head">
                      <Icon size={18} className="icon" aria-hidden="true" />
                      <strong>{v.name}</strong>
                      <Chip tone="mute">{t(KIND_KEY[v.kind])}</Chip>
                      {v.ssd !== null && <Chip tone="mute">{v.ssd ? "SSD" : "HDD"}</Chip>}
                      {v.readonly && <Chip tone="warn">{t("vol.readonly")}</Chip>}
                      <Chip tone={tone}>{tone === "ok" ? t("vol.ok") : tone === "warn" ? t("vol.nearFull") : t("vol.full")}</Chip>
                    </div>
                    <div className="vol-meter" role="img" aria-label={t("vol.aria", { name: v.name, pct, free: fmtBytes(v.free) })}>
                      <span className={`vol-fill vol-${tone}`} style={{ width: `${Math.max(pct, 1)}%` }} />
                    </div>
                    <p className="small muted">
                      {t("vol.detail", { used: fmtBytes(v.used), total: fmtBytes(v.total), free: fmtBytes(v.free), pct })}
                    </p>
                    <p className="small muted mono">{v.mount} · {v.fs}{v.bus ? ` · ${v.bus}` : ""}</p>
                    {onOpen && (v.kind === "internal" || v.kind === "external") && (
                      <button className="btn btn-sm vol-open" onClick={() => onOpen(v)} aria-label={t("vol.openOf", { name: v.name })}>
                        {t("vol.open")}
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </State>
    </Card>
  );
}
