import { ShieldCheck } from "lucide-react";
import { useT } from "../../i18n";
import { Card } from "../../ui";
import { EncryptedDnsLine } from "./EncryptedDns";
import type { WarpStatus } from "./model";
import StrictMode from "./StrictMode";
import { tunActive, type TunStatus } from "./tunModel";
import WebrtcGuard from "./WebrtcGuard";

// Icon: ShieldCheck = protection.

/** Protections that do not depend on the chosen connection. Each protection is one <section>. */
export default function ProtectionCard({ w, failed = false, tun, reload }: { w: WarpStatus | null | undefined; failed?: boolean; tun: TunStatus | null; reload: () => Promise<unknown> }) {
  const t = useT();
  return (
    <Card title={<span className="with-icon"><ShieldCheck size={18} aria-hidden="true" /> {t("proxy.protection")}</span>}>
      <div className="px-protect">
        {w && <StrictMode w={w} tun={tun} reload={reload} />}
        {failed && (
          <section className="stack" aria-labelledby="px-strict">
            <h3 className="h3" id="px-strict">{t("proxy.strict")}</h3>
            <p className="small">{t("proxy.strict.unread")}</p>
          </section>
        )}
        <WebrtcGuard covered={tunActive(tun)} />
        <EncryptedDnsLine />
      </div>
    </Card>
  );
}
