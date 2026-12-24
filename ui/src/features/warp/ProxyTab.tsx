import { useState } from "react";
import { get } from "../../api";
import { State, usePoll } from "../../ui";
import { useRefocus } from "../ui/useRefocus";
import AppsStillOn from "./AppsStillOn";
import ConnectionsCard from "./ConnectionsCard";
import ProtectionCard from "./ProtectionCard";
import StatusCard from "./StatusCard";
import type { EgressStatus } from "./egressModel";
import type { WarpStatus } from "./model";
import type { Cover } from "./proxyModel";
import { tunActive, type TunStatus } from "./tunModel";

const toStatus = () => {
  const h = document.getElementById("px-status");
  h?.scrollIntoView?.({ block: "start" });
  h?.focus({ preventScroll: true });
};

/** Tab Proxy: apa yang terjadi sekarang (Status), lewat mana (Koneksi), dan pengaman tambahan (Perlindungan). */
export default function ProxyTab() {
  useRefocus();
  const wq = usePoll(() => get<WarpStatus>("/api/warp"), 20000);
  const eq = usePoll(() => get<EgressStatus>("/api/egress"), 10000);
  // Percobaan dan penyalaan berjalan dalam hitungan detik, jadi keadaannya dibaca lebih sering selama itu.
  // Pilihan cakupan yang baru ditekan. Di sini karena rincian WARP juga bisa membukanya.
  const [want, setWant] = useState<Cover | null>(null);
  const [fast, setFast] = useState(false);
  const tq = usePoll(async () => {
    const s = await get<TunStatus>("/api/tun");
    setFast(tunActive(s) && s.state !== "on");
    return s;
  }, fast ? 2000 : 10000);
  const tun = tq.data?.state ? tq.data : null;
  const w = wq.data;
  const e = eq.data;
  const ready = !!w && !!e;
  const error = wq.error || eq.error;
  const reload = () => Promise.all([wq.reload(), eq.reload(), tq.reload()]);
  return (
    <div className="stack-l">
      {/* stale: data lama tetap tampil supaya formulir yang sedang diisi tidak hilang karena satu permintaan gagal. */}
      <State loading={!ready && !error} error={error} stale={ready} onRetry={() => void reload()} skeleton="cards">
        {w && e && (
          <div className="stack-l">
            <StatusCard w={w} e={e} tun={tun} tunFailed={!tq.data && !!tq.error} want={want} setWant={setWant} reload={reload} />
            <AppsStillOn />
            <ConnectionsCard w={w} e={e} tun={tun} onAllApps={() => { setWant("all"); toStatus(); }} reload={reload} />
          </div>
        )}
      </State>
      <ProtectionCard w={w} failed={!w && !!wq.error} tun={tun} reload={reload} />
    </div>
  );
}
