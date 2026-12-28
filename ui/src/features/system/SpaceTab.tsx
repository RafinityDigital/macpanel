import { useState } from "react";
import { FolderOpen, FolderSearch, ScanSearch } from "lucide-react";
import { get, getRole } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { Alert, Card, State, useLoad } from "../../ui";
import CleanSection from "../clean/CleanSection";
import { scanAge } from "../clean/model";
import { useAnalysis, type Analysis } from "../clean/useAnalysis";
import DiskPicker from "../volumes/DiskPicker";
import ExtScanCard from "../volumes/ExtScanCard";
import FolderModal from "../volumes/FolderModal";
import UsageRows from "../volumes/UsageRows";
import VolumesCard, { loadVolumes } from "../volumes/VolumesCard";
import type { Volume } from "../volumes/model";
import { missingScans, parseScans, validSel, volsFor, type DiskSel } from "../volumes/volscan";

// Icons: FolderOpen = usage per folder, ScanSearch = analyze again, FolderSearch = look inside a folder.

export default function SpaceTab() {
  const vq = useLoad(loadVolumes);
  const sq = useLoad(() => get<unknown>("/api/sys/vol"));
  const [pick, setPick] = useState<DiskSel>("all");
  const an = useAnalysis();
  const vols = vq.data?.volumes ?? [];
  const internal = vols.find((v) => v.kind === "internal");
  // The picker always shows, also when only the internal disk can be read: a missing external disk must be seen to be missing, not hide the feature as well.
  const sel = validSel(pick, vols);
  const shown = volsFor(sel, vols);
  const scans = parseScans(sq.data);
  // One choice = one focus: All = the capacity of each disk; Internal = folder usage and cleanup; an external disk = the card of that disk.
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
  // The stored result shows at once; the calculation (between ten and twenty seconds) only runs on Analyze again, as a job in the background.
  const q = useLoad(() => get<{ rows: { name: string; kb: number; path?: string }[]; total: number; free: number; at?: number }>("/api/sys/disk"), [an.tick]);
  const [folder, setFolder] = useState<string | null>(null);
  const admin = getRole() === "admin";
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
                <UsageRows rows={q.data.rows.map((r) => ({ name: r.name, bytes: r.kb * 1024, path: r.path }))} used={usedNow} label={t("system.disk.title")} onOpen={admin ? setFolder : undefined} />
                <div className="bks-note">
                  <p className="small muted">{t("system.disk.rest", { sum: fmtBytes(listed), rest: fmtBytes(Math.max(0, usedNow - listed)) })} {admin && t("system.fold.hint")}</p>
                  {admin && (
                    <button type="button" className="btn" onClick={() => setFolder("~")}>
                      <FolderSearch aria-hidden="true" size={16} /> {t("system.fold.home")}
                    </button>
                  )}
                </div>
              </>
            )}
          </>
        )}
      </State>
      {folder && <FolderModal root={folder} onClose={() => setFolder(null)} />}
    </Card>
  );
}
