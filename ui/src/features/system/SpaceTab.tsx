import { useState } from "react";
import { FolderOpen, ScanSearch } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { Alert, Card, State, useLoad } from "../../ui";
import CleanSection from "../clean/CleanSection";
import { scanAge } from "../clean/model";
import { useAnalysis, type Analysis } from "../clean/useAnalysis";
import DiskPicker from "../volumes/DiskPicker";
import ExtScanCard from "../volumes/ExtScanCard";
import UsageRows from "../volumes/UsageRows";
import VolumesCard, { loadVolumes } from "../volumes/VolumesCard";
import type { Volume } from "../volumes/model";
import { missingScans, parseScans, validSel, volsFor, type DiskSel } from "../volumes/volscan";

// Ikon: FolderOpen = pemakaian per folder, ScanSearch = analisis ulang.

export default function SpaceTab() {
  const vq = useLoad(loadVolumes);
  const sq = useLoad(() => get<unknown>("/api/sys/vol"));
  const [pick, setPick] = useState<DiskSel>("all");
  const an = useAnalysis();
  const vols = vq.data?.volumes ?? [];
  const internal = vols.find((v) => v.kind === "internal");
  // Pemilih selalu tampil, juga bila hanya disk internal yang terbaca: disk eksternal yang hilang harus terlihat hilang, bukan ikut menyembunyikan fiturnya.
  const sel = validSel(pick, vols);
  const shown = volsFor(sel, vols);
  const scans = parseScans(sq.data);
  // Satu pilihan = satu fokus: Semua = kapasitas tiap disk; Internal = pemakaian folder dan pembersihan; disk eksternal = kartu disk itu.
  const open = (v: Volume) => setPick(v.kind === "internal" ? "internal" : v.mount);
  return (
    <div className="stack-l">
      {(vq.data || vq.error) && <DiskPicker vols={vols} failed={!!vq.error} sel={sel} onSel={setPick} />}
      {sel === "all" && <VolumesCard q={vq} onOpen={open} missing={missingScans(scans, vols)} />}
      {sel === "internal" && (
        <>
          <Disk name={internal?.name} used={internal?.used} an={an} />
          <CleanSection an={an} />
        </>
      )}
      {sel !== "all" && shown.filter((v) => v.kind === "external").map((v) => <ExtScanCard key={v.mount} vol={v} scan={scans[v.mount]} onDone={sq.reload} />)}
    </div>
  );
}

function Disk({ name, used, an }: { name?: string; used?: number; an: Analysis }) {
  const t = useT();
  // Hasil tersimpan tampil seketika; penghitungan (belasan detik) hanya berjalan saat Analisis ulang, sebagai job di latar.
  const q = useLoad(() => get<{ rows: { name: string; kb: number }[]; total: number; free: number; at?: number }>("/api/sys/disk"), [an.tick]);
  const now = Math.floor(Date.now() / 1000);
  const usedNow = used ?? (q.data ? q.data.total - q.data.free : 0);
  const listed = (q.data?.rows ?? []).reduce((a, r) => a + r.kb * 1024, 0);
  return (
    <Card
      title={name ? t("system.disk.titleOf", { name }) : t("system.disk.title")}
      icon={FolderOpen}
      action={
        <button type="button" className="btn" onClick={an.all} aria-disabled={an.busy}>
          <ScanSearch aria-hidden="true" size={16} /> {t(an.busy ? "system.an.busy" : "system.cl.rescan")}
        </button>
      }
    >
      {an.error && <Alert tone="warn">{an.error}</Alert>}
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        {q.data && (
          <>
            <p className="px-line">{t("system.disk.d1", { free: fmtBytes(q.data.free), total: fmtBytes(q.data.total) })}</p>
            {typeof q.data.at === "number" && <p className="small muted">{t("vol.scan.meta", { age: scanAge(q.data.at, now) })}</p>}
            {q.data.rows.length > 0 && (
              <>
                <UsageRows rows={q.data.rows.map((r) => ({ name: r.name, bytes: r.kb * 1024 }))} used={usedNow} label={t("system.disk.title")} />
                <p className="small muted">{t("system.disk.rest", { sum: fmtBytes(listed), rest: fmtBytes(Math.max(0, usedNow - listed)) })}</p>
              </>
            )}
          </>
        )}
      </State>
    </Card>
  );
}
