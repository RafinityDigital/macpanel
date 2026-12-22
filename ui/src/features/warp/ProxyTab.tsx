import { get } from "../../api";
import { Alert, State, usePoll } from "../../ui";
import AppsStillOn from "./AppsStillOn";
import ConnectionsCard from "./ConnectionsCard";
import ProtectionCard from "./ProtectionCard";
import StatusCard from "./StatusCard";
import type { EgressStatus } from "./egressModel";
import type { WarpStatus } from "./model";

/** Tab Proxy: apa yang terjadi sekarang (Status), lewat mana (Koneksi), dan pengaman tambahan (Perlindungan). */
export default function ProxyTab() {
  const wq = usePoll(() => get<WarpStatus>("/api/warp"), 20000);
  const eq = usePoll(() => get<EgressStatus>("/api/egress"), 10000);
  const w = wq.data;
  const e = eq.data;
  const ready = !!w && !!e;
  const error = wq.error || eq.error;
  const reload = () => Promise.all([wq.reload(), eq.reload()]);
  return (
    <div className="stack">
      <State loading={!ready && !error} error={ready ? "" : error} onRetry={() => void reload()} skeleton="cards">
        {w && e && (
          <div className="stack">
            {/* Data lama tetap tampil supaya formulir yang sedang diisi tidak hilang karena satu permintaan gagal. */}
            {error && <Alert>{error}</Alert>}
            <StatusCard w={w} e={e} reload={reload} />
            <AppsStillOn />
            <ConnectionsCard w={w} e={e} reload={reload} />
          </div>
        )}
      </State>
      <ProtectionCard />
    </div>
  );
}
