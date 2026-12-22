import { useState } from "react";
import { FolderOpen, RotateCw } from "lucide-react";
import { errText, get, post } from "../../api";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { fmtBytes } from "../../lib";
import { Alert, Card, State, useLoad } from "../../ui";
import CleanSection from "../clean/CleanSection";
import MemSection from "../clean/MemSection";
import { scanAge } from "../clean/model";
import DiskPicker from "../volumes/DiskPicker";
import ExtScanCard from "../volumes/ExtScanCard";
import UsageRows from "../volumes/UsageRows";
import VolumesCard, { loadVolumes } from "../volumes/VolumesCard";
import type { Volume } from "../volumes/model";
import { parseScans, showInternal, validSel, volsFor, type DiskSel } from "../volumes/volscan";

// Ikon: FolderOpen = pemakaian per folder, RotateCw = hitung ulang.

export default function SpaceTab() {
  const vq = useLoad(loadVolumes);
  const sq = useLoad(() => get<unknown>("/api/sys/vol"));
  const [pick, setPick] = useState<DiskSel>("all");
  const vols = vq.data?.volumes ?? [];
  const sel = validSel(pick, vols);
  const shown = volsFor(sel, vols);
  const scans = parseScans(sq.data);
  const internal = vols.find((v) => v.kind === "internal");
  // Satu pilihan = satu fokus, supaya kartu tidak menumpuk:
  // Semua = ringkasan kapasitas tiap disk (tombol "Lihat isi" membuka disknya) + memori;
  // Internal = pemakaian folder di Mac + pembersihan (termasuk file besar) + memori;
  // disk eksternal = satu kartu disk itu (folder dan file besar dalam tab).
  const open = (v: Volume) => setPick(v.kind === "internal" ? "internal" : v.mount);
  return (
    <div className="stack-l">
      {vols.length > 0 && <DiskPicker vols={vols} sel={sel} onSel={setPick} />}
      {sel === "all" && <VolumesCard q={vq} onOpen={open} />}
      {sel === "internal" && <Disk name={internal?.name} used={internal?.used} />}
      {sel !== "all" && shown.filter((v) => v.kind === "external").map((v) => <ExtScanCard key={v.mount} vol={v} scan={scans[v.mount]} onDone={sq.reload} />)}
      {sel === "internal" && <CleanSection />}
      {showInternal(sel) && <MemSection />}
    </div>
  );
}

function Disk({ name, used }: { name?: string; used?: number }) {
  const t = useT();
  // Hasil tersimpan tampil seketika; du (belasan detik) hanya berjalan saat Hitung ulang, sebagai job di latar.
  const q = useLoad(() => get<{ rows: { name: string; kb: number }[]; total: number; free: number; at?: number }>("/api/sys/disk"));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const recount = () => {
    setBusy(true);
    setErr("");
    post<{ job: number }>("/api/sys/disk/recount", {})
      .then((r) => trackJob(r.job, t("system.disk.job"), () => { setBusy(false); q.reload(); }))
      .catch((e) => { setErr(errText(e)); setBusy(false); });
  };
  const now = Math.floor(Date.now() / 1000);
  return (
    <Card title={name ? t("system.disk.titleOf", { name }) : t("system.disk.title")} icon={FolderOpen} action={<button className="btn" onClick={recount} disabled={busy}><RotateCw aria-hidden="true" size={16} /> {busy ? t("system.disk.counting") : t("system.disk.recount")}</button>}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        {q.data && (
          <>
            <p className="small muted ext-detail">
              <span>{t("system.disk.d1", { free: fmtBytes(q.data.free), total: fmtBytes(q.data.total) })}</span>
              {typeof q.data.at === "number" && <span>{t("vol.scan.meta", { age: scanAge(q.data.at, now) })}</span>}
            </p>
            {err && <Alert>{err}</Alert>}
            <UsageRows rows={q.data.rows.map((r) => ({ name: r.name, bytes: r.kb * 1024 }))} used={used ?? q.data.total - q.data.free} label={t("system.disk.title")} />
          </>
        )}
      </State>
    </Card>
  );
}
