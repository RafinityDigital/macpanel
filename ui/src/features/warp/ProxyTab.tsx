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

/** The Proxy tab: what is happening now (Status), through what (Connections), and extra safeguards (Protection). */
export default function ProxyTab() {
  useRefocus();
  const wq = usePoll(() => get<WarpStatus>("/api/warp"), 20000);
  const eq = usePoll(() => get<EgressStatus>("/api/egress"), 10000);
  // Trials and turning on take seconds, so the state is read more often during that time.
  // The coverage choice that was just pressed. It is here because the WARP details can open it too.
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
      {/* stale: the old data stays visible, so that a form being filled in does not disappear because one request failed. */}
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
