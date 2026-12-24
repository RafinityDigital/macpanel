import { useState } from "react";
import { HardDrive, Usb } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { fmtBytes } from "../../lib";
import { Alert, Card, Chip, State, Tag, useLoad } from "../../ui";
import { EmptyState } from "../ui/EmptyState";
import { useNoteExpire } from "../ui/useExpire";
import DriveRelease from "./DriveRelease";
import { driveVolAt, loadDrives, unmountedVols, type Drive, type DriveVol } from "./drives";
import { KIND_KEY, fullness, usedPct, type Volume } from "./model";

export type VolumesLoad = { data: { volumes: Volume[] } | null; loading: boolean; error: string; reload: () => void };
export const loadVolumes = () => get<{ volumes: Volume[] }>("/api/sys/volumes");

/**
 * Disk yang terpasang (internal dan eksternal), dibaca dari mount, ditambah disk eksternal yang tercolok tetapi belum terpasang.
 * Volume di disk eksternal fisik bisa dipasang (Pasang) dan dilepas/dikeluarkan (Lepas); disk internal tidak pernah diberi tombol.
 * `show` menyaring sesuai pilihan disk.
 */
export default function VolumesCard({ q, show, onOpen, missing = [] }: { q: VolumesLoad; show?: (v: Volume) => boolean; onOpen?: (v: Volume) => void; missing?: string[] }) {
  const t = useT();
  const dq = useLoad(loadDrives);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const [mounting, setMounting] = useState<string | null>(null);
  const [release, setRelease] = useState<{ vol: DriveVol; drive: Drive } | null>(null);
  const vols = (q.data?.volumes ?? []).filter((v) => !show || show(v));
  const disks = dq.data?.disks ?? [];
  const loose = unmountedVols(disks);
  // Dikatakan hanya bila kedua daftar benar-benar terbaca; gagal membaca bukan berarti tidak ada disk.
  const noExternal = !show && !!q.data && !!dq.data && !dq.error && disks.length === 0 && !vols.some((v) => v.kind === "external");
  // Yang tercolok tetapi belum terpasang sudah punya barisnya sendiri di bawah.
  const gone = missing.filter((n) => !loose.some((x) => x.vol.name === n));
  const reload = () => {
    q.reload();
    dq.reload();
  };
  const finished = (ok: boolean, text: string) => {
    setNote({ tone: ok ? "ok" : "bad", text });
    reload();
  };
  const mount = async (vol: DriveVol) => {
    if (mounting !== null) return;
    setNote(null);
    setMounting(vol.id);
    try {
      const r = await post<{ job: number }>("/api/sys/drive", { action: "mount", id: vol.id });
      trackJob(r.job, t("drive.job.mount", { name: vol.name }), (j) => {
        setMounting(null);
        finished(j.status === "ok", t(j.status === "ok" ? "drive.done.mount" : "drive.fail", { name: vol.name }));
      });
    } catch (x) {
      setMounting(null);
      setNote({ tone: "bad", text: errText(x) });
    }
  };
  // Tidak ada tombol muat ulang di kartu: "Muat ulang" di bilah atas sudah membaca ulang keduanya.
  return (
    <Card title={t("vol.title")} icon={HardDrive}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        {q.data && (
          <div className="stack">
            <p className="small muted">{t("vol.intro", { n: vols.length })}</p>
            {note && <Alert tone={note.tone}>{note.text}</Alert>}
            <ul className={onOpen ? "vol-grid" : "stack vol-list"}>
              {vols.map((v) => {
                const pct = usedPct(v);
                const tone = fullness(pct);
                const Icon = v.kind === "external" ? Usb : HardDrive;
                const canOpen = !!onOpen && (v.kind === "internal" || v.kind === "external");
                const ext = v.kind === "external" ? driveVolAt(disks, v.mount) : v.kind === "image" ? driveVolAt(dq.data?.images ?? [], v.mount) : null;
                return (
                  <li key={v.mount} className="vol">
                    <div className="row vol-head">
                      <Icon size={18} className="icon" aria-hidden="true" />
                      <strong>{v.name}</strong>
                      <Tag>{t(KIND_KEY[v.kind])}</Tag>
                      {v.ssd !== null && <Tag>{v.ssd ? "SSD" : "HDD"}</Tag>}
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
                    {(canOpen || ext) && (
                      <div className="row vol-actions">
                        {canOpen && (
                          <button className="btn" onClick={() => onOpen?.(v)} aria-label={t(v.kind === "internal" ? "vol.openCleanOf" : "vol.openOf", { name: v.name })}>
                            {t(v.kind === "internal" ? "vol.openClean" : "vol.open")}
                          </button>
                        )}
                        {ext && (
                          <button className="btn" onClick={() => setRelease(ext)} aria-label={t(ext.drive.image ? "drive.ejectOf" : "drive.releaseOf", { name: v.name })}>
                            {t(ext.drive.image ? "drive.eject" : "drive.release")}
                          </button>
                        )}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
            {gone.length > 0 && <p className="small muted">{t("vol.gone", { list: gone.join(", ") })}</p>}
            {dq.error && <p className="small muted">{t("drive.listFail")}</p>}
            {noExternal && (
              <EmptyState
                kind="off"
                icon={Usb}
                compact
                title={t("drive.none")}
                desc={t("drive.noneHint")}
                action={{ label: t("drive.recheck"), onClick: reload, disabled: q.loading || dq.loading }}
              />
            )}
            {loose.length > 0 && (
              <section className="stack" aria-labelledby="drive-loose">
                <h3 id="drive-loose" className="h3">{t("drive.loose")}</h3>
                <p className="small muted">{t("drive.looseIntro")}</p>
                <ul className={onOpen ? "vol-grid" : "stack vol-list"}>
                  {loose.map(({ vol, drive }) => (
                    <li key={vol.id} className="vol">
                      <div className="row vol-head">
                        <Usb size={18} className="icon" aria-hidden="true" />
                        <strong>{vol.name}</strong>
                        <Tag>{t("vol.kind.external")}</Tag>
                        <Chip tone="warn">{t("drive.unmounted")}</Chip>
                        {vol.locked && <Chip tone="warn">{t("drive.locked")}</Chip>}
                      </div>
                      <p className="small muted">{t("drive.looseDetail", { size: fmtBytes(vol.size), fs: vol.fs || t("drive.fsUnknown"), disk: drive.name })}</p>
                      <p className="small muted mono">{vol.id}{drive.bus ? ` · ${drive.bus}` : ""}</p>
                      {vol.locked ? (
                        <p className="small muted">{t("drive.lockedHint")}</p>
                      ) : !vol.mountable ? (
                        <p className="small muted">{t("drive.unknownFs")}</p>
                      ) : (
                        <div className="row vol-actions">
                          <button className="btn btn-primary" aria-disabled={mounting !== null} onClick={() => mount(vol)} aria-label={t("drive.mountOf", { name: vol.name })}>
                            {mounting === vol.id ? t("drive.mounting") : t("drive.mount")}
                          </button>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        )}
      </State>
      {release && <DriveRelease vol={release.vol} drive={release.drive} onClose={() => setRelease(null)} onDone={finished} />}
    </Card>
  );
}
